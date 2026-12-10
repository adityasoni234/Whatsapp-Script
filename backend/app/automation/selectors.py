"""All WhatsApp Web DOM knowledge lives here (and in the JS snippets of playwright_adapter.py).

WhatsApp changes its markup without notice. Every lookup uses an ordered list of candidate selectors; if none match,
the adapter raises and the engine halts instead of guessing. Update this file when WhatsApp changes.
"""

SELECTORS = {
    # logged-in state
    "chat_list": ['#pane-side', 'div[aria-label="Chat list"]', 'div[data-testid="chat-list"]'],
    # logged-out state
    "qr": ['canvas[aria-label*="QR" i]', 'div[data-ref] canvas', 'div[data-testid="qrcode"]', 'div[data-ref]'],
    # opened chat
    "header": ['#main header', 'header[data-testid="conversation-header"]'],
    "composer": ['footer div[contenteditable="true"][role="textbox"]', 'footer div[contenteditable="true"][data-tab]',
                 'div[contenteditable="true"][data-tab="10"]'],
    "send_button": ['footer button[aria-label="Send"]', 'footer [data-testid="send"]',
                    'footer span[data-icon="send"]'],
    # outgoing / incoming message rows (data-id starts with true_ for outgoing)
    "outgoing": ['#main div[data-id^="true_"]'],
    "all_messages": ['#main div[data-id]'],
    "message_text": ['span.selectable-text', 'span[data-testid="selectable-text"]', '.copyable-text'],
    "attach": ['footer button[aria-label="Attach"]', 'footer [data-icon="plus"]', 'footer [data-icon="attach-menu-plus"]',
               'footer [data-testid="clip"]'],
    "file_input": ['input[type="file"][accept*="image"]'],
    # Current WhatsApp reuses the normal compose box as the caption box inside the image preview, so it is the fallback.
    "caption": ['div[contenteditable="true"][aria-label*="caption" i]', 'div[contenteditable="true"][aria-placeholder*="caption" i]',
                '[data-animate-modal-body] div[contenteditable="true"]', 'div[role="dialog"] div[contenteditable="true"]',
                'div[contenteditable="true"][data-testid="conversation-compose-box-input"]',
                'footer div[contenteditable="true"][role="textbox"]'],
    "media_send": ['div[role="button"][aria-label^="Send"]:not(footer *)', 'div[role="button"][aria-label="Send"]:not(footer *)', 'button[aria-label="Send"]:not(footer *)',
                   '[data-icon="wds-ic-send-filled"]:not(footer *)', '[data-icon="send"]:not(footer *)'],
    "dialogs": ['div[role="dialog"]', '[data-animate-modal-popup="true"]', 'div[role="alert"]'],
}

# Tick icon -> level. Order matters (most specific first).
STATUS_ICONS = [
    ("msg-dblcheck-ack", "read"), ("msg-dblcheck", "delivered"), ("msg-check", "sent"), ("msg-time", "pending"),
]

INVALID_NUMBER_PHRASES = [
    "phone number shared via url is invalid", "isn't on whatsapp", "is not on whatsapp",
    "not registered on whatsapp", "invalid phone number",
]

# Text inside a dialog/alert that means we must stop and let the human look.
BLOCKER_PHRASES = [
    "account is restricted", "temporarily banned", "has been banned", "unusual activity", "too many",
    "verify you", "captcha", "not a robot", "suspicious", "we couldn't verify", "violat", "spam",
    "limit", "blocked from", "try again later",
]

# Offline / connectivity banners
NETWORK_PHRASES = ["computer not connected", "trying to reach phone", "connecting to whatsapp", "waiting for network",
                   "no internet"]

# Informational "what's new" pop-ups WhatsApp shows now and then. They are harmless: the adapter dismisses them
# (never when the same dialog also contains a restriction/network phrase) instead of stopping the campaign.
ANNOUNCEMENT_PHRASES = ["what's new", "what’s new", "whats new", "new on whatsapp", "introducing", "you can now",
                        "new feature", "try it now", "learn more about"]

# Short-lived progress dialogs WhatsApp shows while it opens a chat ("Starting chat… Cancel"). These are NOT problems:
# the adapter keeps waiting for them to disappear instead of treating them as unexpected UI.
TRANSIENT_PHRASES = ["starting chat", "opening chat", "loading chat", "syncing", "loading your chats"]
