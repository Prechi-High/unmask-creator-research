from src.contacts import extract_contacts
from src.database import normalize_email


def test_gmail_normalization():
    assert normalize_email("John.Doe+test@gmail.com") == "johndoe@gmail.com"


def test_extract_email():
    contacts = extract_contacts("Business: hello@example.com", "bio")
    assert contacts[0].contact_value == "hello@example.com"
