from src.contacts import extract_contacts
from src.database import Database, normalize_email


def test_gmail_normalization():
    assert normalize_email("John.Doe+test@gmail.com") == "johndoe@gmail.com"


def test_extract_email():
    contacts = extract_contacts("Business: hello@example.com", "bio")
    assert contacts[0].contact_value == "hello@example.com"


def test_gmail_normalization_variants():
    from src.database import normalize_gmail
    cases = {
        "li.ber+skin@gmail.com": "liber@gmail.com",
        "Li.Ber@gmail.com": "liber@gmail.com",
        "LIBER@googlemail.com": "liber@gmail.com",
        "Jane.Doe+beauty@googlemail.com": "janedoe@gmail.com",
        "person@example.com": "person@example.com",
    }
    for raw, expected in cases.items():
        assert normalize_gmail(raw) == expected


def test_gmail_normalization_cases():
    cases = {
        "LI.BER+SKIN@gmail.com": "liber@gmail.com",
        "li.ber+skin@gmail.com": "liber@gmail.com",
        "john.doe@gmail.com": "johndoe@gmail.com",
        "john.doe+ugc@googlemail.com": "johndoe@gmail.com",
        " Jane@Example.com ": "jane@example.com",
    }
    for raw, expected in cases.items():
        assert normalize_email(raw) == expected
    assert normalize_email("li.ber+skin@gmail.com") == normalize_email("liber@gmail.com")


def test_duplicate_check_matches_outreach_and_suppression(tmp_path):
    db = Database(tmp_path / "db.sqlite")
    db.conn.execute("INSERT INTO outreach_history (platform, handle, normalized_handle, normalized_email) VALUES (?, ?, ?, ?)", ("tiktok", "@CreatorOne", "creatorone", "liber@gmail.com"))
    db.conn.execute("INSERT INTO suppression_list (platform, handle, normalized_handle, email, normalized_email, reason, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)", ("instagram", "@CreatorTwo", "creatortwo", "Jane.Doe+old@gmail.com", "janedoe@gmail.com", "test", "now"))
    db.conn.commit()
    assert db.is_previously_contacted("tiktok", "@CREATORONE", ["other@example.com"])
    assert db.is_previously_contacted("instagram", "@newhandle", ["jane.doe@gmail.com"])
    assert not db.is_previously_contacted("tiktok", "newhandle", ["new@example.com"])
    db.close()
