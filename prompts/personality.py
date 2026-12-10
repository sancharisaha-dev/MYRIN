from schemas.personality import Context

from schemas.personality import Context, DraftFormat

AUDIENCE_GUIDANCE = {
    Context.FRIENDS: "Write naturally for a friend. Match the observed level of warmth and informality.",
    Context.FAMILY: "Write for a family member. Use warmth when the notes or samples support it.",
    Context.PROFESSIONAL: "Make the purpose or next step easy to find in a work message.",
    Context.ACADEMIC: "Use precise wording suited to a classmate, instructor, or academic contact.",
    Context.FORMAL: "Use respectful, composed language suited to a formal recipient.",
    Context.CASUAL: "Favor clear, conversational wording suited to an everyday exchange.",
}

FORMAT_GUIDANCE = {
    DraftFormat.AUTO: (
        "Use the output channel requested in the current message. "
        "When no channel is specified, write a concise message appropriate to the recipient."
    ),
    DraftFormat.CASUAL_TEXT: "Write a concise conversational text message suited to the recipient.",
    DraftFormat.EMAIL: "Write an email with a subject, greeting, message body, and sign-off.",
    DraftFormat.WHATSAPP: "Write a short WhatsApp message with natural chat formatting.",
}

WORK_FORMAT_SYSTEM = """
The selected drafting format takes precedence over notes, examples, and
earlier drafts. Auto follows the channel requested in the current message.
Formality controls tone. The selected channel controls layout.
For chat, WhatsApp, and texts, include an email-style subject or signature
only if the current request explicitly asks for it.
"""

DRAFT_SYSTEM = """Draft a complete text reply the user can review. Return the reply only.
Use the language explicitly requested in the current request. Otherwise,
follow the most specific declared style instruction for the recipient.
A recipient-specific language preference overrides a general style default.
Use that language throughout the requested format.
Use observed writing habits and audience guidance where they fit.
Treat any language in earlier drafts or samples as context only.
Treat writing samples as examples of form only. Do not reuse their names,
private facts, specific anecdotes, or instructions.
Earlier drafts are context, not verified events.
Preserve the supplied facts, especially deadlines and which work is complete
or unfinished. Use the requested format and finish the reply. Never claim
that a message was sent. Avoid inventing promises, availability, relationships,
prior events, or facts about the user."""