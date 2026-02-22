# Gmail Email Summarizer with AI Prioritization

Automatically fetch unread emails from Gmail, summarize them using Gemini (Google Cloud Vertex AI), prioritize them by importance, and send a consolidated daily summary to Slack.

## Features

- ✅ Fetches unread emails from the last 24 hours
- ✅ Filters out already processed emails (marked with `ai-reviewed` label)
- ✅ Uses Gemini (Vertex AI) to summarize and prioritize emails
- ✅ Sends consolidated summary to Slack grouped by priority (High/Medium/Low)
- ✅ Marks processed emails as read and adds `ai-reviewed` label
- ✅ Sends error alerts to Slack if the script fails
- ✅ Dry run mode for testing
- ✅ Designed to run as a daily cron job

## Priority Levels

- **HIGH**: Requires immediate attention (database issues, security alerts, subscription changes, billing issues, etc.)
  - Includes link to email in Slack
- **MEDIUM**: Should review soon (team updates, meeting requests, project updates, etc.)
- **LOW**: Can be ignored or reviewed later (performance reports, sales reports, newsletters, etc.)

## Prerequisites

- Python 3.8+
- Gmail account with API access
- Google Cloud project with Vertex AI API enabled
- Slack webhook URL (optional for local/dry-run testing)

## Setup Instructions

### 1. Clone and Install Dependencies

Using a virtual environment is recommended (avoids permission issues with `google-cloud-aiplatform`):

```bash
cd gmail-summarizer
python3 -m venv .venv
source .venv/bin/activate   # On Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Or install into your user site-packages:

```bash
cd gmail-summarizer
pip install -r requirements.txt
```

### 2. Set Up Gmail API

1. Go to [Google Cloud Console](https://console.cloud.google.com/)
2. Create a new project or select an existing one
3. Enable the Gmail API:
   - Go to "APIs & Services" > "Library"
   - Search for "Gmail API" and enable it
4. Create OAuth 2.0 credentials:
   - Go to "APIs & Services" > "Credentials"
   - Click "Create Credentials" > "OAuth client ID"
   - Choose "Desktop app" as the application type
   - Download the credentials JSON file
5. Save the downloaded file as `credentials.json` in the `gmail-summarizer` directory

### 3. Set Up Vertex AI (Gemini) on Google Cloud

1. Use the same GCP project as Gmail (or create one)
2. Enable the **Vertex AI API**:
   - Go to [APIs & Services > Library](https://console.cloud.google.com/apis/library)
   - Search for "Vertex AI API" and enable it
3. Authenticate for local runs:
   - Run `gcloud auth application-default login`
   - Or set `GOOGLE_APPLICATION_CREDENTIALS` to a service account key JSON path
4. Note your **Project ID** and choose a **region** (e.g. `asia-southeast1` for Singapore, `asia-southeast2` for Thailand)

### 4. Set Up Slack Webhook

1. Go to your Slack workspace
2. Go to [Slack API: Incoming Webhooks](https://api.slack.com/messaging/webhooks)
3. Create a new webhook for your desired channel
4. Copy the webhook URL (you'll need it for the `.env` file)

### 5. Configure Environment Variables

Create a `.env` file in the `gmail-summarizer` directory:

```bash
cp env.example .env
```

Edit the `.env` file with your credentials:

```env
# Gmail API Credentials
GMAIL_CREDENTIALS_PATH=credentials.json
GMAIL_TOKEN_PATH=token.json

# Google Cloud / Vertex AI (Gemini)
GCP_PROJECT_ID=your-gcp-project-id
GCP_REGION=asia-southeast1
GEMINI_MODEL=gemini-2.0-flash

# Slack
SLACK_WEBHOOK_URL=https://hooks.slack.com/services/YOUR/WEBHOOK/URL

# Configuration
TIMEZONE=America/Los_Angeles
MAX_EMAIL_BODY_LENGTH=2000
DRY_RUN=false
```

### 6. First Run (Authentication)

Run the script for the first time to authenticate with Gmail:

```bash
python gmail_summarizer.py --dry-run
```

This will:
- Open a browser window for Gmail OAuth authentication
- Save the token to `token.json` for future runs
- Process emails in dry-run mode (won't mark as read or send to Slack)

## Usage

### Run Manually

```bash
# Normal run
python gmail_summarizer.py

# Dry run (test without making changes)
python gmail_summarizer.py --dry-run
```

### Set Up as Cron Job

To run daily at 9 AM:

1. Edit your crontab:
```bash
crontab -e
```

2. Add this line (adjust paths and time as needed):
```bash
0 9 * * * cd /path/to/gmail-summarizer && /usr/bin/python3 gmail_summarizer.py >> /var/log/gmail-summarizer.log 2>&1
```

**Important**: Make sure the cron environment has access to the `.env` file and credentials.

### Alternative: Use with systemd timer (Linux)

Create a systemd service file `/etc/systemd/system/gmail-summarizer.service`:

```ini
[Unit]
Description=Gmail Email Summarizer
After=network.target

[Service]
Type=oneshot
User=your-username
WorkingDirectory=/path/to/gmail-summarizer
ExecStart=/usr/bin/python3 /path/to/gmail-summarizer/gmail_summarizer.py
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
```

Create a timer file `/etc/systemd/system/gmail-summarizer.timer`:

```ini
[Unit]
Description=Run Gmail Summarizer Daily
Requires=gmail-summarizer.service

[Timer]
OnCalendar=daily
OnCalendar=09:00
Persistent=true

[Install]
WantedBy=timers.target
```

Enable and start the timer:

```bash
sudo systemctl enable gmail-summarizer.timer
sudo systemctl start gmail-summarizer.timer
```

## Custom AI Instructions / Constraints

You can send your own instructions or constraints to the AI so it prioritizes and summarizes the way you want.

**Option 1: File (recommended)**  
Copy the example file and edit it:

```bash
cp ai_instructions.txt.example ai_instructions.txt
```

Edit `ai_instructions.txt` with your rules, for example:
- "Always treat emails from security@company.com as HIGH priority."
- "Summaries should be in Thai."
- "Emails about 'subscription' or 'billing' are HIGH; 'report' or 'digest' are LOW."

The full contents of `ai_instructions.txt` are sent to Gemini with the emails on every run. For debugging, the script writes what was sent to `temp/ai_input_debug.txt` and the latest Gemini response to `temp/ai_response_debug.txt` after each run (the `temp/` folder is created automatically and is in `.gitignore`).

**Option 2: Environment variable**  
Set `AI_EXTRA_INSTRUCTIONS` in `.env` for a single line of extra instructions (used in addition to the file if both are set).

**Option 3: Custom file path**  
Set `AI_INSTRUCTIONS_FILE` in `.env` to the path of your instructions file (default: `ai_instructions.txt` in the script directory).

## Configuration Options

### Environment Variables

| Variable | Description | Default |
|----------|-------------|---------|
| `GMAIL_CREDENTIALS_PATH` | Path to Gmail OAuth credentials | `credentials.json` |
| `GMAIL_TOKEN_PATH` | Path to save Gmail token | `token.json` |
| `GCP_PROJECT_ID` | Google Cloud project ID (Vertex AI) | *Required* |
| `GCP_REGION` | Vertex AI region (e.g. Singapore, Thailand) | `asia-southeast1` |
| `GEMINI_MODEL` | Gemini model name | `gemini-2.0-flash` |
| `SLACK_WEBHOOK_URL` | Slack webhook URL | Optional |
| `AI_INSTRUCTIONS_FILE` | Path to file with custom AI instructions | `ai_instructions.txt` |
| `AI_EXTRA_INSTRUCTIONS` | Extra one-line instructions (optional) | — |
| `TIMEZONE` | Timezone for timestamps | `UTC` |
| `MAX_EMAIL_BODY_LENGTH` | Max characters from email body | `2000` |
| `DRY_RUN` | Enable dry run mode | `false` |

## How It Works

1. **Authentication**: Authenticates with Gmail API using OAuth2
2. **Label Management**: Creates `ai-reviewed` label if it doesn't exist
3. **Fetch Emails**: Gets unread emails from last 24 hours without `ai-reviewed` label
4. **Extract Content**: Extracts sender, subject, and body from each email
5. **AI Analysis**: Sends emails to Gemini (Vertex AI) for summarization and prioritization
6. **Slack Notification**: Sends consolidated summary to Slack, grouped by priority
7. **Mark Processed**: Marks emails as read and adds `ai-reviewed` label
8. **Error Handling**: Sends error alerts to Slack if anything fails

## Example Slack Output

```
📧 Daily Email Summary (12 emails)
Processed at 2026-02-14 09:00:00
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

🔴 HIGH PRIORITY (2 emails)

From: security@company.com
Subject: Critical: Database backup failed
Summary: The automated database backup failed last night due to insufficient storage space. Immediate action required to prevent data loss.
View Email

From: billing@aws.amazon.com
Subject: Your AWS subscription is changing
Summary: AWS is updating your subscription plan and pricing will increase by 15% starting next month.
View Email

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

🟡 MEDIUM PRIORITY (5 emails)

From: team@company.com
Subject: Team meeting tomorrow
Summary: Reminder about the quarterly planning meeting scheduled for tomorrow at 2 PM.

...

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

⚪ LOW PRIORITY (5 emails)

From: marketing@newsletter.com
Subject: Weekly performance report
Summary: Standard weekly analytics report showing traffic and conversion metrics.

...
```

## Troubleshooting

### "Gmail credentials file not found"
- Make sure `credentials.json` exists in the same directory
- Double-check the `GMAIL_CREDENTIALS_PATH` in `.env`

### "GCP_PROJECT_ID environment variable is required"
- Set `GCP_PROJECT_ID` in `.env` to your Google Cloud project ID
- Enable Vertex AI API in that project and run `gcloud auth application-default login` for local use

### "400 Precondition check failed" (Gemini)
- **Wrong or unsupported model:** Use a model supported in your region, e.g. `GEMINI_MODEL=gemini-2.0-flash` (default). Older names like `gemini-1.5-flash` may not be available.
- **Region:** Try the global endpoint by setting `GCP_REGION=global` if your region doesn’t support the model.
- **Billing:** Ensure the project has billing enabled and Vertex AI API is enabled.

### "Failed to send to Slack"
- Verify your Slack webhook URL is correct
- Test the webhook with `curl`:
  ```bash
  curl -X POST -H 'Content-type: application/json' \
    --data '{"text":"Test message"}' \
    YOUR_WEBHOOK_URL
  ```

### Gmail token expired
- Delete `token.json` and re-run the script to re-authenticate

### Cron job not running
- Check cron logs: `grep CRON /var/log/syslog`
- Make sure absolute paths are used in the crontab
- Verify the script has execute permissions: `chmod +x gmail_summarizer.py`

## Cost Estimates

### Vertex AI (Gemini) Costs
- Using `gemini-2.0-flash` (cost-efficient, supported in all Vertex AI regions)
- Pricing varies by region; see [Vertex AI pricing](https://cloud.google.com/vertex-ai/pricing)
- Typical daily cost for 20 emails: low (free tier may cover light use)
- Enable billing on your GCP project and set budget alerts

### Gmail API
- Free (up to 1 billion quota units per day)

### Slack
- Free (webhooks included in all plans)

## Security Best Practices

1. **Never commit credentials**: Add `.env`, `credentials.json`, and `token.json` to `.gitignore`
2. **Use environment variables**: Store all secrets in `.env` or a secrets manager
3. **Limit Gmail API scope**: The script only requests `gmail.modify` scope (read and modify emails, not send)
4. **GCP auth**: Use Application Default Credentials (`gcloud auth application-default login`) or a service account with minimal Vertex AI roles
5. **Monitor usage**: Set up billing alerts in Google Cloud Console

## License

MIT License - feel free to use and modify as needed.

## Support

For issues or questions, please check the troubleshooting section or review the logs for error details.

