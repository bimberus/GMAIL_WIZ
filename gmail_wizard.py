import os
import time
import base64
import re
from datetime import datetime, timezone
from dateutil.relativedelta import relativedelta
import email
from email.utils import parseaddr

from dotenv import load_dotenv
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
import google.generativeai as genai

# Load environment variables
load_dotenv()

# --- CONFIGURATION ---
# Set DRY_RUN to False to actually modify emails in your account
DRY_RUN = os.getenv("DRY_RUN", "True").lower() in ("true", "1", "t")

# Path to your OAuth2 client secret JSON file
# Priority: 1. GMAIL_CREDS_PATH env var, 2. local credentials.json
GMAIL_CREDS_PATH = os.getenv("GMAIL_CREDS_PATH", "credentials.json").strip('"').strip("'")
TOKEN_PATH = "token.json"

# Senders that should NEVER be touched
WHITELIST_SENDERS = {
    "boss@example.com",
    "important_alerts@example.com",
    # Add more email addresses as needed
}

# The scopes required by the script (modify allows archiving and label management)
SCOPES = ['https://www.googleapis.com/auth/gmail.modify']

# LLM Configuration (Gemini)
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = "gemini-1.5-flash" # Hardcode to ensure correct string for now

# --- UTILITY FUNCTIONS ---

def get_gmail_service():
    """Authenticates the user and creates a Gmail API service instance."""
    creds = None
    if os.path.exists(TOKEN_PATH):
        print(f"Found existing token at: {TOKEN_PATH}")
        creds = Credentials.from_authorized_user_file(TOKEN_PATH, SCOPES)
    
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            print("Token expired. Refreshing...")
            creds.refresh(Request())
        else:
            print(f"Attempting to load credentials from: {GMAIL_CREDS_PATH}")
            if not os.path.exists(GMAIL_CREDS_PATH):
                print(f"ERROR: Credentials file NOT FOUND at {GMAIL_CREDS_PATH}")
                raise FileNotFoundError(f"Credentials file not found at {GMAIL_CREDS_PATH}")
            
            try:
                flow = InstalledAppFlow.from_client_secrets_file(GMAIL_CREDS_PATH, SCOPES)
                # This opens a local browser for the user to login.
                print("Action Required: Please complete the login flow in your browser.")
                creds = flow.run_local_server(port=0)
            except Exception as e:
                print(f"CRITICAL ERROR during OAuth flow: {e}")
                raise e

        # Save credentials for future use
        with open(TOKEN_PATH, 'w') as token:
            token.write(creds.to_json())
            print(f"New token saved to: {TOKEN_PATH}")
            
    return build('gmail', 'v1', credentials=creds)

def get_header(headers, name):
    """Extracts a specific header by name from the payload headers."""
    for header in headers:
        if header['name'].lower() == name.lower():
            return header['value']
    return ""

def extract_email_address(sender_header):
    """Extracts just the email address from a generic sender string ('Name <email@domain.com>')."""
    _, email_addr = parseaddr(sender_header)
    return email_addr.lower()

def extract_domain(email_address):
    """Extracts the domain from an email address."""
    if '@' in email_address:
        return email_address.split('@')[1]
    return "unknown_domain"

def is_older_than_two_years(internal_date_ms):
    """Checks if the email is older than 2 years based on its internalDate."""
    email_date = datetime.fromtimestamp(int(internal_date_ms) / 1000.0, tz=timezone.utc)
    two_years_ago = datetime.now(timezone.utc) - relativedelta(years=2)
    return email_date < two_years_ago

def parse_body(payload):
    """Recursively parse the email payload to get plain text body."""
    if 'parts' in payload:
        for part in payload['parts']:
            if part['mimeType'] == 'text/plain':
                if 'data' in part['body']:
                    return base64.urlsafe_b64decode(part['body']['data']).decode('utf-8')
            elif 'parts' in part:
                res = parse_body(part)
                if res: return res
    elif payload['mimeType'] == 'text/plain' and 'data' in payload['body']:
         return base64.urlsafe_b64decode(payload['body']['data']).decode('utf-8')
    return ""

def classify_email_with_llm(subject, body):
    """Uses Gemini to classify the email."""
    if not GEMINI_API_KEY:
        return "UNKNOWN (No API Key)"
        
    try:
        genai.configure(api_key=GEMINI_API_KEY)
        # Using gemini-flash-latest for maximum reliability across accounts
        model = genai.GenerativeModel("models/gemini-flash-latest")
        
        prompt = f"""
You are an email triage assistant. Read the following email snippet and classify it into exactly ONE of the following three categories:
1. needs reply
2. needs action
3. FYI only

Reply with ONLY the exact string from the options above.

Subject: {subject}
Body starts:
{body[:2000]} # Including more context for Gemini
"""
        response = model.generate_content(prompt)
        category = response.text.strip().lower()
        
        # Validation
        for valid in ["needs reply", "needs action", "fyi only"]:
            if valid in category:
                return valid
        return "fyi only" # fallback
    except Exception as e:
        print(f"    [GEMINI ERROR] {e}")
        return "fyi only" # Safe fallback

def ensure_label_exists(service, label_name):
    """Ensures a label exists in the user's account and returns its ID."""
    results = service.users().labels().list(userId='me').execute()
    labels = results.get('labels', [])
    
    for label in labels:
        if label['name'].lower() == label_name.lower():
            return label['id']
            
    if DRY_RUN:
        print(f"    [DRY RUN] Would create new label: '{label_name}'")
        return f"DRY_RUN_ID_{label_name}"
    
    # Create the label
    label_object = {
        'name': label_name,
        'labelListVisibility': 'labelShow',
        'messageListVisibility': 'show'
    }
    try:
        created_label = service.users().labels().create(userId='me', body=label_object).execute()
        return created_label['id']
    except Exception as e:
        print(f"    [ERROR] Could not create label {label_name}: {e}")
        return None

# --- MAIN LOGIC ---

def process_emails():
    print(f"Starting Email Wizard... (DRY_RUN: {DRY_RUN})")
    
    try:
        service = get_gmail_service()
    except Exception as e:
        print(f"Failed to initialize Gmail Service: {e}")
        return

    # Cache for label IDs to avoid excessive API calls
    label_cache = {}
    
    # Needs Reply, Needs Action, FYI label setup
    llm_labels = {
        "needs reply": "Needs Reply",
        "needs action": "Needs Action",
        "fyi only": "FYI Only"
    }
    
    page_token = None
    batch_size = 100
    total_processed = 0
    
    while True:
        print(f"\nFetching batch of {batch_size} unread emails...")
        results = service.users().messages().list(
            userId='me', 
            q='is:unread', 
            maxResults=batch_size,
            pageToken=page_token
        ).execute()
        
        messages = results.get('messages', [])
        if not messages:
            print("No more unread messages found.")
            break
            
        for msg in messages:
            msg_id = msg['id']
            msg_full = service.users().messages().get(userId='me', id=msg_id, format='full').execute()
            
            headers = msg_full['payload']['headers']
            internal_date = msg_full['internalDate']
            current_labels = msg_full.get('labelIds', [])
            
            subject = get_header(headers, 'Subject')
            sender_raw = get_header(headers, 'From')
            sender_email = extract_email_address(sender_raw)
            
            print(f"\nProcessing ID: {msg_id}")
            print(f"  From: {sender_email}")
            print(f"  Subject: {subject}")
            
            # --- WHITELIST CHECK ---
            if sender_email in WHITELIST_SENDERS:
                print("  -> SKIPPED: Sender is in whitelist.")
                continue
                
            labels_to_add = set()
            labels_to_remove = set()
            should_archive = False
            
            # --- PASS 1: Archive Promotional or Older than 2 years ---
            is_promo = 'CATEGORY_PROMOTIONS' in current_labels
            is_old = is_older_than_two_years(internal_date)
            
            if is_promo or is_old:
                reason = "Promotional" if is_promo else "Older than 2 years"
                print(f"  -> PASS 1 [ARCHIVE]: Matched rule ({reason})")
                should_archive = True
                
            # --- PASS 2: Apply Label Based on Sender Domain ---
            domain = extract_domain(sender_email)
            print(f"  -> PASS 2 [DOMAIN]: Domain is '{domain}'")
            if domain not in label_cache:
                label_cache[domain] = ensure_label_exists(service, domain)
            if label_cache[domain]:
                labels_to_add.add(label_cache[domain])
                
            # --- PASS 3: LLM Classification ---
            body = parse_body(msg_full['payload'])
            llm_category = classify_email_with_llm(subject, body)
            print(f"  -> PASS 3 [LLM]: Classified as '{llm_category}'")
            
            target_label_name = llm_labels.get(llm_category)
            if target_label_name:
                if target_label_name not in label_cache:
                    label_cache[target_label_name] = ensure_label_exists(service, target_label_name)
                if label_cache[target_label_name]:
                    labels_to_add.add(label_cache[target_label_name])
                    
            # --- APPLY ACTIONS ---
            if should_archive and 'INBOX' in current_labels:
                labels_to_remove.add('INBOX')
                
            # Ignore label operations if ID is a mock ID from dry run
            real_add = [lbl for lbl in labels_to_add if not lbl.startswith("DRY_RUN")]
            real_remove = [lbl for lbl in labels_to_remove if not lbl.startswith("DRY_RUN")]
            
            if DRY_RUN:
                print(f"  [DRY RUN ACTIONS] Would add labels: {[lbl for lbl in labels_to_add]}")
                print(f"  [DRY RUN ACTIONS] Would remove labels: {[lbl for lbl in labels_to_remove]}")
                if should_archive:
                    print(f"  [DRY RUN ACTIONS] Would archive email.")
            else:
                body_mod = {}
                if real_add: body_mod['addLabelIds'] = real_add
                if real_remove: body_mod['removeLabelIds'] = real_remove
                
                if body_mod:
                    try:
                        service.users().messages().modify(userId='me', id=msg_id, body=body_mod).execute()
                        print(f"  [SUCCESS] Labels updated.")
                    except Exception as e:
                        print(f"  [ERROR] Failed to modify message: {e}")
                else:
                    print("  [SUCCESS] No operations needed on this email.")
                    
        total_processed += len(messages)
        print(f"\n--- Batch complete. Total processed so far: {total_processed} ---")
        
        page_token = results.get('nextPageToken')
        if not page_token:
            break
            
    print("\nProcessing finished!")

if __name__ == "__main__":
    process_emails()
