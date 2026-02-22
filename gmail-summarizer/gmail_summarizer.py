#!/usr/bin/env python3
"""
Gmail Email Summarizer with AI Prioritization
Fetches unread emails from the last 24 hours, summarizes them using Gemini (GCP Vertex AI),
prioritizes them, and sends a consolidated summary to Slack.
"""

import os
import sys
import json
import logging
from datetime import datetime, timedelta
from typing import List, Dict, Optional
import argparse
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from bs4 import BeautifulSoup
import vertexai
from vertexai.generative_models import GenerativeModel, GenerationConfig
from slack_sdk.webhook import WebhookClient
from dotenv import load_dotenv

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Gmail API scopes
SCOPES = ['https://www.googleapis.com/auth/gmail.modify']

class GmailSummarizer:
    """Main class for Gmail email summarization and Slack notification."""
    
    def __init__(self, dry_run: bool = False):
        """Initialize the Gmail Summarizer.
        
        Args:
            dry_run: If True, don't mark emails as read or send to Slack
        """
        self.dry_run = dry_run
        self.load_config()
        self.gmail_service = None
        self.ai_reviewed_label_id = None
        
    def load_config(self):
        """Load configuration from environment variables."""
        load_dotenv()
        
        self.gmail_credentials_path = os.getenv('GMAIL_CREDENTIALS_PATH', 'credentials.json')
        self.gmail_token_path = os.getenv('GMAIL_TOKEN_PATH', 'token.json')
        self.gcp_project_id = os.getenv('GCP_PROJECT_ID')
        self.gcp_region = os.getenv('GCP_REGION', 'asia-southeast1')
        self.gemini_model = os.getenv('GEMINI_MODEL', 'gemini-2.0-flash')
        self.slack_webhook_url = os.getenv('SLACK_WEBHOOK_URL')
        self.timezone = os.getenv('TIMEZONE', 'UTC')
        self.max_email_body_length = int(os.getenv('MAX_EMAIL_BODY_LENGTH', '2000'))
        self.ai_instructions_file = os.getenv('AI_INSTRUCTIONS_FILE', 'ai_instructions.txt')
        self.ai_extra_instructions = (os.getenv('AI_EXTRA_INSTRUCTIONS') or '').strip()
        
        # Validate required configuration
        if not self.gcp_project_id:
            raise ValueError("GCP_PROJECT_ID environment variable is required")
        # SLACK_WEBHOOK_URL is optional (e.g. for local testing); alerts/summary skipped if not set
        
        logger.info(f"Configuration loaded. Dry run mode: {self.dry_run}")
    
    def _load_ai_instructions(self) -> str:
        """Load custom instructions from file and/or env. Return empty string if none set."""
        parts = []
        # File: resolve path relative to script dir if not absolute
        instructions_path = self.ai_instructions_file
        if not os.path.isabs(instructions_path):
            instructions_path = os.path.join(
                os.path.dirname(os.path.abspath(__file__)),
                instructions_path,
            )
        if os.path.isfile(instructions_path):
            try:
                with open(instructions_path, "r", encoding="utf-8") as f:
                    content = f.read().strip()
                if content:
                    parts.append(content)
            except Exception as e:
                logger.warning(f"Could not read AI instructions file {instructions_path}: {e}")
        if self.ai_extra_instructions:
            parts.append(self.ai_extra_instructions)
        return "\n\n".join(parts) if parts else ""
    
    def authenticate_gmail(self):
        """Authenticate with Gmail API using OAuth2."""
        creds = None
        
        # Load token if it exists
        if os.path.exists(self.gmail_token_path):
            creds = Credentials.from_authorized_user_file(self.gmail_token_path, SCOPES)
        
        # If no valid credentials, let the user log in
        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                logger.info("Refreshing Gmail credentials...")
                creds.refresh(Request())
            else:
                if not os.path.exists(self.gmail_credentials_path):
                    raise FileNotFoundError(
                        f"Gmail credentials file not found: {self.gmail_credentials_path}\n"
                        "Please follow setup instructions in README.md"
                    )
                logger.info("Starting Gmail OAuth flow...")
                flow = InstalledAppFlow.from_client_secrets_file(
                    self.gmail_credentials_path, SCOPES
                )
                creds = flow.run_local_server(port=0)
            
            # Save credentials for next run
            with open(self.gmail_token_path, 'w') as token:
                token.write(creds.to_json())
            logger.info(f"Gmail credentials saved to {self.gmail_token_path}")
        
        self.gmail_service = build('gmail', 'v1', credentials=creds)
        logger.info("Gmail API authenticated successfully")
    
    def get_or_create_label(self, label_name: str) -> str:
        """Get or create a Gmail label.
        
        Args:
            label_name: Name of the label
            
        Returns:
            Label ID
        """
        try:
            # List all labels
            results = self.gmail_service.users().labels().list(userId='me').execute()
            labels = results.get('labels', [])
            
            # Check if label exists
            for label in labels:
                if label['name'] == label_name:
                    logger.info(f"Found existing label: {label_name}")
                    return label['id']
            
            # Create label if it doesn't exist
            logger.info(f"Creating new label: {label_name}")
            label_object = {
                'name': label_name,
                'labelListVisibility': 'labelShow',
                'messageListVisibility': 'show'
            }
            created_label = self.gmail_service.users().labels().create(
                userId='me', body=label_object
            ).execute()
            logger.info(f"Label created: {label_name} (ID: {created_label['id']})")
            return created_label['id']
            
        except HttpError as error:
            logger.error(f"Error managing label: {error}")
            raise
    
    def get_unread_emails_last_24h(self) -> List[Dict]:
        """Fetch unread emails from the last 24 hours that don't have ai-reviewed label.
        
        Returns:
            List of email data dictionaries
        """
        try:
            # Calculate timestamp for 24 hours ago
            twenty_four_hours_ago = datetime.now() - timedelta(hours=24)
            after_timestamp = int(twenty_four_hours_ago.timestamp())
            
            # Build query
            query = f'is:unread after:{after_timestamp} -label:ai-reviewed'
            logger.info(f"Searching for emails with query: {query}")
            
            # Search for emails
            results = self.gmail_service.users().messages().list(
                userId='me',
                q=query
            ).execute()
            
            messages = results.get('messages', [])
            logger.info(f"Found {len(messages)} unread emails in the last 24 hours")
            
            if not messages:
                return []
            
            # Fetch full email data
            emails = []
            for message in messages:
                email_data = self.get_email_details(message['id'])
                if email_data:
                    emails.append(email_data)
            
            logger.info(f"Successfully fetched {len(emails)} emails")
            return emails
            
        except HttpError as error:
            logger.error(f"Error fetching emails: {error}")
            raise
    
    def get_email_details(self, message_id: str) -> Optional[Dict]:
        """Fetch detailed information about an email.
        
        Args:
            message_id: Gmail message ID
            
        Returns:
            Dictionary with email details
        """
        try:
            message = self.gmail_service.users().messages().get(
                userId='me',
                id=message_id,
                format='full'
            ).execute()
            
            headers = message['payload']['headers']
            subject = next((h['value'] for h in headers if h['name'].lower() == 'subject'), 'No Subject')
            sender = next((h['value'] for h in headers if h['name'].lower() == 'from'), 'Unknown Sender')
            date = next((h['value'] for h in headers if h['name'].lower() == 'date'), '')
            
            # Extract email body
            body = self.extract_email_body(message['payload'])
            
            # Truncate body if too long
            if len(body) > self.max_email_body_length:
                body = body[:self.max_email_body_length] + "... [truncated]"
            
            # Generate Gmail URL
            gmail_url = f"https://mail.google.com/mail/u/0/#inbox/{message_id}"
            
            return {
                'id': message_id,
                'subject': subject,
                'sender': sender,
                'date': date,
                'body': body,
                'url': gmail_url
            }
            
        except HttpError as error:
            logger.error(f"Error fetching email {message_id}: {error}")
            return None
    
    def extract_email_body(self, payload: Dict) -> str:
        """Extract plain text body from email payload.
        
        Args:
            payload: Email payload from Gmail API
            
        Returns:
            Plain text body
        """
        body = ""
        
        if 'parts' in payload:
            for part in payload['parts']:
                if part['mimeType'] == 'text/plain':
                    if 'data' in part['body']:
                        import base64
                        body = base64.urlsafe_b64decode(part['body']['data']).decode('utf-8')
                        break
                elif part['mimeType'] == 'text/html':
                    if 'data' in part['body']:
                        import base64
                        html_body = base64.urlsafe_b64decode(part['body']['data']).decode('utf-8')
                        # Parse HTML to extract text
                        soup = BeautifulSoup(html_body, 'lxml')
                        body = soup.get_text(separator=' ', strip=True)
                        break
                elif 'parts' in part:
                    # Recursive for nested parts
                    body = self.extract_email_body(part)
                    if body:
                        break
        elif 'body' in payload and 'data' in payload['body']:
            import base64
            data = payload['body']['data']
            body = base64.urlsafe_b64decode(data).decode('utf-8')
            
            # If it's HTML, parse it
            if payload.get('mimeType') == 'text/html':
                soup = BeautifulSoup(body, 'lxml')
                body = soup.get_text(separator=' ', strip=True)
        
        # Clean up whitespace
        body = ' '.join(body.split())
        return body
    
    def summarize_and_prioritize_emails(self, emails: List[Dict]) -> Dict[str, List[Dict]]:
        """Use Gemini (Vertex AI) to summarize and prioritize emails.
        
        Args:
            emails: List of email dictionaries
            
        Returns:
            Dictionary with emails grouped by priority (high, medium, low)
        """
        if not emails:
            return {'high': [], 'medium': [], 'low': []}
        
        logger.info(f"Sending {len(emails)} emails to Gemini for summarization...")
        
        # Load custom instructions / constraints (file + env)
        custom_instructions = self._load_ai_instructions()
        
        # Prepare emails for Gemini
        emails_text = ""
        for idx, email in enumerate(emails, 1):
            emails_text += f"\n--- Email {idx} ---\n"
            emails_text += f"From: {email['sender']}\n"
            emails_text += f"Subject: {email['subject']}\n"
            emails_text += f"Body: {email['body']}\n"
        
        # Create prompt
        prompt = f"""You are an AI assistant helping to prioritize and summarize emails. 

Analyze the following {len(emails)} emails and:
1. Summarize each email in 1-2 concise sentences
2. Assign a priority level: HIGH, MEDIUM, or LOW

Priority Guidelines:
- HIGH: Requires immediate attention (database issues, security alerts, critical system failures, subscription changes, billing issues, authentication problems, data breaches)
- MEDIUM: Should review soon (team updates, meeting requests, important notifications, project updates)
- LOW: Can be ignored or reviewed later (performance reports, sales reports, newsletters, marketing emails, automated reports)

Return your response as a JSON array with this exact structure:
[
  {{
    "email_number": 1,
    "priority": "HIGH",
    "summary": "Brief summary here"
  }},
  ...
]

Emails to analyze:
{emails_text}

Return ONLY the JSON array, no other text."""
        
        # Prepend custom instructions/constraints if provided
        if custom_instructions:
            prompt = (
                "Additional instructions or constraints (follow these when prioritizing and summarizing):\n"
                "---\n"
                f"{custom_instructions}\n"
                "---\n\n"
                + prompt
            )
            logger.info("Custom AI instructions included in prompt")

        # Write what will be sent to AI to a temp file for validation
        system_content = "You are a helpful assistant that analyzes and prioritizes emails. Always respond with valid JSON."
        ai_input_debug = (
            "=== SYSTEM MESSAGE ===\n"
            f"{system_content}\n\n"
            "=== USER MESSAGE (PROMPT) ===\n"
            f"{prompt}\n"
        )
        script_dir = os.path.dirname(os.path.abspath(__file__))
        temp_dir = os.path.join(script_dir, "temp")
        os.makedirs(temp_dir, exist_ok=True)
        debug_path = os.path.join(temp_dir, "ai_input_debug.txt")
        with open(debug_path, "w", encoding="utf-8") as f:
            f.write(ai_input_debug)
        logger.info(f"AI input written to {debug_path} for validation")

        try:
            # Call Vertex AI Gemini API
            vertexai.init(project=self.gcp_project_id, location=self.gcp_region)
            model = GenerativeModel(
                self.gemini_model,
                system_instruction="You are a helpful assistant that analyzes and prioritizes emails. Always respond with valid JSON only, no markdown or extra text.",
                generation_config=GenerationConfig(
                    temperature=0.3,
                    max_output_tokens=2000,
                ),
            )
            response = model.generate_content(prompt)
            
            if not response.candidates or not response.candidates[0].content.parts:
                raise ValueError("Gemini returned empty or blocked response")
            
            response_text = response.text.strip()
            logger.info("Gemini response received")
            
            # Write latest AI response to file for debugging
            response_debug_path = os.path.join(temp_dir, "ai_response_debug.txt")
            with open(response_debug_path, "w", encoding="utf-8") as f:
                f.write(f"=== GEMINI RESPONSE ({datetime.now().strftime('%Y-%m-%d %H:%M:%S')}) ===\n\n")
                f.write(response_text)
            logger.info(f"AI response written to {response_debug_path} for debugging")
            
            # Extract JSON from response (in case there's extra text)
            if response_text.startswith('```json'):
                response_text = response_text[7:]
            if response_text.startswith('```'):
                response_text = response_text[3:]
            if response_text.endswith('```'):
                response_text = response_text[:-3]
            response_text = response_text.strip()
            
            analysis = json.loads(response_text)
            
            # Group emails by priority
            prioritized = {'high': [], 'medium': [], 'low': []}
            
            for item in analysis:
                email_num = item['email_number'] - 1  # Convert to 0-based index
                if email_num < len(emails):
                    email = emails[email_num].copy()
                    email['priority'] = item['priority']
                    email['summary'] = item['summary']
                    
                    priority_key = item['priority'].lower()
                    if priority_key in prioritized:
                        prioritized[priority_key].append(email)
                    else:
                        # Default to medium if unknown priority
                        prioritized['medium'].append(email)
            
            logger.info(f"Emails prioritized - High: {len(prioritized['high'])}, "
                       f"Medium: {len(prioritized['medium'])}, Low: {len(prioritized['low'])}")
            
            return prioritized
            
        except Exception as error:
            logger.error(f"Error in Gemini summarization: {error}")
            raise
    
    def send_to_slack(self, prioritized_emails: Dict[str, List[Dict]], total_count: int):
        """Send consolidated summary to Slack.
        
        Args:
            prioritized_emails: Dictionary with emails grouped by priority
            total_count: Total number of emails processed
        """
        if not self._is_slack_webhook_configured():
            logger.warning("Slack webhook URL not configured or is placeholder, skipping summary")
            self._print_summary(prioritized_emails, total_count)
            return
        
        try:
            webhook = WebhookClient(self.slack_webhook_url)
            
            # Build message
            message_blocks = []
            
            # Header (include [DRY RUN] when in dry run)
            header_text = f"📧 Daily Email Summary ({total_count} emails)"
            if self.dry_run:
                header_text += " [DRY RUN]"
            message_blocks.append({
                "type": "header",
                "text": {
                    "type": "plain_text",
                    "text": header_text
                }
            })
            
            message_blocks.append({
                "type": "context",
                "elements": [{
                    "type": "mrkdwn",
                    "text": f"Processed at {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}" + (" (no emails marked read)" if self.dry_run else "")
                }]
            })
            
            message_blocks.append({"type": "divider"})
            
            # High Priority
            if prioritized_emails['high']:
                message_blocks.append({
                    "type": "section",
                    "text": {
                        "type": "mrkdwn",
                        "text": f"*🔴 HIGH PRIORITY* ({len(prioritized_emails['high'])} emails)"
                    }
                })
                
                for email in prioritized_emails['high']:
                    message_blocks.append({
                        "type": "section",
                        "text": {
                            "type": "mrkdwn",
                            "text": (
                                f"*From:* {email['sender']}\n"
                                f"*Subject:* {email['subject']}\n"
                                f"*Summary:* {email['summary']}\n"
                                f"<{email['url']}|View Email>"
                            )
                        }
                    })
                
                message_blocks.append({"type": "divider"})
            
            # Medium Priority
            if prioritized_emails['medium']:
                message_blocks.append({
                    "type": "section",
                    "text": {
                        "type": "mrkdwn",
                        "text": f"*🟡 MEDIUM PRIORITY* ({len(prioritized_emails['medium'])} emails)"
                    }
                })
                
                for email in prioritized_emails['medium']:
                    message_blocks.append({
                        "type": "section",
                        "text": {
                            "type": "mrkdwn",
                            "text": (
                                f"*From:* {email['sender']}\n"
                                f"*Subject:* {email['subject']}\n"
                                f"*Summary:* {email['summary']}"
                            )
                        }
                    })
                
                message_blocks.append({"type": "divider"})
            
            # Low Priority
            if prioritized_emails['low']:
                message_blocks.append({
                    "type": "section",
                    "text": {
                        "type": "mrkdwn",
                        "text": f"*⚪ LOW PRIORITY* ({len(prioritized_emails['low'])} emails)"
                    }
                })
                
                for email in prioritized_emails['low']:
                    message_blocks.append({
                        "type": "section",
                        "text": {
                            "type": "mrkdwn",
                            "text": (
                                f"*From:* {email['sender']}\n"
                                f"*Subject:* {email['subject']}\n"
                                f"*Summary:* {email['summary']}"
                            )
                        }
                    })
                
                message_blocks.append({"type": "divider"})
            
            # Send to Slack
            response = webhook.send(blocks=message_blocks)
            
            if response.status_code == 200:
                logger.info("Summary sent to Slack successfully")
            else:
                logger.error(f"Failed to send to Slack: {response.status_code} - {response.body}")
                raise Exception(f"Slack webhook failed: {response.status_code}")
                
        except Exception as error:
            logger.error(f"Error sending to Slack: {error}")
            raise
    
    def _print_summary(self, prioritized_emails: Dict[str, List[Dict]], total_count: int):
        """Print summary to console (for dry run mode)."""
        print(f"\n{'='*80}")
        print(f"DAILY EMAIL SUMMARY ({total_count} emails)")
        print(f"{'='*80}\n")
        
        for priority, label, emoji in [
            ('high', 'HIGH PRIORITY', '🔴'),
            ('medium', 'MEDIUM PRIORITY', '🟡'),
            ('low', 'LOW PRIORITY', '⚪')
        ]:
            if prioritized_emails[priority]:
                print(f"\n{emoji} {label} ({len(prioritized_emails[priority])} emails)")
                print("-" * 80)
                
                for email in prioritized_emails[priority]:
                    print(f"\nFrom: {email['sender']}")
                    print(f"Subject: {email['subject']}")
                    print(f"Summary: {email['summary']}")
                    if priority == 'high':
                        print(f"URL: {email['url']}")
    
    def mark_emails_processed(self, emails: List[Dict]):
        """Mark emails as read and add ai-reviewed label.
        
        Args:
            emails: List of email dictionaries
        """
        if self.dry_run:
            logger.info(f"[DRY RUN] Would mark {len(emails)} emails as read and add ai-reviewed label")
            return
        
        try:
            for email in emails:
                # Add label and mark as read
                self.gmail_service.users().messages().modify(
                    userId='me',
                    id=email['id'],
                    body={
                        'addLabelIds': [self.ai_reviewed_label_id],
                        'removeLabelIds': ['UNREAD']
                    }
                ).execute()
            
            logger.info(f"Marked {len(emails)} emails as processed")
            
        except HttpError as error:
            logger.error(f"Error marking emails as processed: {error}")
            raise
    
    def _is_slack_webhook_configured(self) -> bool:
        """Return True if Slack webhook URL is set and looks valid (not a placeholder)."""
        url = (self.slack_webhook_url or "").strip()
        if not url or "hooks.slack.com" not in url:
            return False
        if "your_slack" in url.lower() or "example" in url.lower() or "placeholder" in url.lower():
            return False
        return True

    def send_error_alert_to_slack(self, error_message: str):
        """Send error alert to Slack.
        
        Args:
            error_message: Error message to send
        """
        if self.dry_run:
            logger.info("[DRY RUN] Skipping error alert to Slack")
            return
        if not self._is_slack_webhook_configured():
            logger.warning("Slack webhook URL not configured or is placeholder, skipping error alert")
            return
        try:
            webhook = WebhookClient(self.slack_webhook_url)
            
            message_blocks = [
                {
                    "type": "header",
                    "text": {
                        "type": "plain_text",
                        "text": "🚨 Gmail Summarizer Error"
                    }
                },
                {
                    "type": "section",
                    "text": {
                        "type": "mrkdwn",
                        "text": f"*Error:*\n```{error_message}```"
                    }
                },
                {
                    "type": "context",
                    "elements": [{
                        "type": "mrkdwn",
                        "text": f"Failed at {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
                    }]
                }
            ]
            
            webhook.send(blocks=message_blocks)
            logger.info("Error alert sent to Slack")
            
        except Exception as slack_error:
            logger.error(f"Failed to send error alert to Slack: {slack_error}")
    
    def run(self):
        """Main execution flow."""
        try:
            logger.info("Starting Gmail Summarizer...")
            
            # Authenticate with Gmail
            self.authenticate_gmail()
            
            # Get or create ai-reviewed label
            self.ai_reviewed_label_id = self.get_or_create_label('ai-reviewed')
            
            # Fetch unread emails from last 24 hours
            emails = self.get_unread_emails_last_24h()
            
            if not emails:
                logger.info("No unread emails found in the last 24 hours")
                return
            
            # Summarize and prioritize with Gemini
            prioritized_emails = self.summarize_and_prioritize_emails(emails)
            
            # Send to Slack
            self.send_to_slack(prioritized_emails, len(emails))
            
            # Mark emails as processed
            self.mark_emails_processed(emails)
            
            logger.info("Gmail Summarizer completed successfully")
            
        except Exception as error:
            error_msg = f"{type(error).__name__}: {str(error)}"
            logger.error(f"Gmail Summarizer failed: {error_msg}")
            
            # Send error alert to Slack (skipped in dry run)
            self.send_error_alert_to_slack(error_msg)
            
            # In dry run, exit cleanly so you can still validate Gmail + ai_input_debug.txt
            if self.dry_run:
                logger.info("[DRY RUN] Exiting without re-raising (check temp/ai_input_debug.txt for payload)")
                return
            raise


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(description='Gmail Email Summarizer with AI Prioritization')
    parser.add_argument(
        '--dry-run',
        action='store_true',
        help='Run without marking emails as read or sending to Slack'
    )
    
    args = parser.parse_args()
    
    # Check if DRY_RUN env var is set
    dry_run = args.dry_run or os.getenv('DRY_RUN', '').lower() in ('true', '1', 'yes')
    
    summarizer = GmailSummarizer(dry_run=dry_run)
    summarizer.run()


if __name__ == '__main__':
    main()

