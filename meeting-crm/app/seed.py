"""Sample data so the dashboard can be explored without calling Claude.

Every name and company here is made up.
"""

from datetime import date, timedelta

from . import db
from .schemas import CallAnalysis

D = lambda n: (date.today() + timedelta(days=n)).isoformat()

SAMPLES = [
    ("Website revamp - discovery", -6, """Me: Thanks for making time, Kavita. Tell me what's not working with the current site.
Kavita (Khan Furniture): Honestly, nobody can find the catalogue on mobile. 70% of our enquiries come from Instagram on phones.
Me: Got it. Who else needs to sign off?
Kavita: Rohan, our director. Budget is around 4 to 5 lakh.
Me: I'll send the scope document by Friday. Can you share last year's analytics?
Kavita: Yes, I'll send the Google Analytics access tomorrow.""", {
        "summary": "Discovery call with Kavita Bose at Khan Furniture about a mobile-first website revamp. 70% of enquiries come from Instagram on mobile and the catalogue is hard to find. Budget is ₹4-5L; director Rohan signs off.",
        "company": "Khan Furniture", "company_type": "client",
        "people": [{"name": "Kavita Bose", "company": "Khan Furniture", "role": "Marketing Head"},
                   {"name": "Rohan Khan", "company": "Khan Furniture", "role": "Director"}],
        "score": {"overall": 82, "discovery": 88, "next_steps": 85, "pricing": 70, "rapport": 84,
                  "went_well": ["Found the core pain (mobile catalogue)", "Identified the decision maker and budget"],
                  "improve": ["Ask what a successful launch looks like in numbers", "Book the next call before hanging up"]},
        "promises": [{"owner": "me", "person": "Me", "text": "Send the scope document", "due": D(-2)},
                     {"owner": "them", "person": "Kavita Bose", "text": "Share Google Analytics access", "due": D(-5)}],
        "follow_up": {"to": "Kavita Bose", "subject": "Khan Furniture website - next steps",
                      "body": "Hi Kavita,\n\nThanks for today. Quick recap:\n- Priority: a mobile-first catalogue for Instagram visitors\n- Budget: ₹4-5L, Rohan to sign off\n\nI'll send the scope document by Friday. Could you share Google Analytics access when you get a chance?\n\nBest,\n"},
        "deal": {"title": "Khan Furniture - website revamp", "stage": "Proposal", "value": "₹4.5L",
                 "next_step": "Send scope doc, then walk Rohan through it", "client_said_yes": False},
        "prep_next_call": ["Bring 2 mobile catalogue references", "Ask Rohan about the launch deadline",
                           "Confirm whether product photography is in scope", "Check the GA data for the mobile bounce rate"],
    }),
    ("Partnership sync - Sen Publishing", -3, """Me: Arjun, how did the pilot go with your authors?
Arjun (Sen Publishing): Good. Three authors want landing pages. We can refer them to you if you give us 10%.
Me: That works. I'll draft a simple referral agreement.
Arjun: Great, I'll intro you to the first author next week.""", {
        "summary": "Sync with Arjun at Sen Publishing. Their pilot went well and three authors want landing pages. Arjun proposed a 10% referral fee, which was agreed in principle.",
        "company": "Sen Publishing", "company_type": "partner",
        "people": [{"name": "Arjun Sen", "company": "Sen Publishing", "role": "Partner"}],
        "score": {"overall": 74, "discovery": 65, "next_steps": 80, "pricing": 78, "rapport": 80,
                  "went_well": ["Agreed referral terms quickly"],
                  "improve": ["Ask for the authors' timelines and budgets", "Put a date on the first intro"]},
        "promises": [{"owner": "me", "person": "Me", "text": "Draft the referral agreement (10%)", "due": D(2)},
                     {"owner": "them", "person": "Arjun Sen", "text": "Intro the first author", "due": D(4)}],
        "follow_up": {"to": "Arjun Sen", "subject": "Referral agreement + first intro",
                      "body": "Hi Arjun,\n\nGreat to hear the pilot went well. I'll send a one-page referral agreement (10% on referred projects) in the next couple of days. Looking forward to the first author intro next week.\n\nCheers,\n"},
        "deal": {"title": "Sen Publishing - referral partnership", "stage": "Negotiation", "value": "",
                 "next_step": "Send referral agreement", "client_said_yes": False},
        "prep_next_call": ["Have the agreement ready to sign", "Prepare an author landing-page package with fixed pricing"],
    }),
    ("Ahluwalia Wines - proposal review", -1, """Simran (Ahluwalia Wines): We went through the proposal. Let's go ahead with the WhatsApp ordering option.
Me: Fantastic! I'll send the invoice for the 40% advance today.
Simran: I'll get the payment done this week and send the product list.""", {
        "summary": "Simran at Ahluwalia Wines approved the proposal and chose the WhatsApp ordering option. A 40% advance invoice is going out today.",
        "company": "Ahluwalia Wines", "company_type": "client",
        "people": [{"name": "Simran Ahluwalia", "company": "Ahluwalia Wines", "role": "Owner"}],
        "score": {"overall": 91, "discovery": 85, "next_steps": 95, "pricing": 92, "rapport": 90,
                  "went_well": ["Closed the deal", "Locked in the advance payment"],
                  "improve": ["Confirm a kickoff date on the call"]},
        "promises": [{"owner": "me", "person": "Me", "text": "Send the invoice for the 40% advance", "due": D(-1)},
                     {"owner": "them", "person": "Simran Ahluwalia", "text": "Pay the advance", "due": D(3)},
                     {"owner": "them", "person": "Simran Ahluwalia", "text": "Send the product list", "due": D(3)}],
        "follow_up": {"to": "Simran Ahluwalia", "subject": "Welcome aboard - advance invoice attached",
                      "body": "Hi Simran,\n\nThank you for going ahead! As discussed, I've attached the invoice for the 40% advance. Once the product list comes in we'll get started on the WhatsApp ordering flow.\n\nWarm regards,\n"},
        "deal": {"title": "Ahluwalia Wines - WhatsApp ordering", "stage": "Won", "value": "₹2.8L",
                 "next_step": "Kickoff once the advance is paid", "client_said_yes": True},
        "prep_next_call": ["Prepare the kickoff agenda", "Collect logo and brand colours", "Decide the WhatsApp Business API provider"],
    }),
]


def seed() -> None:
    db.init()
    with db.connect() as conn:
        existing = {r["title"] for r in conn.execute("SELECT title FROM calls")}
        for title, offset, transcript, data in SAMPLES:
            if title in existing:
                continue
            cid = db.upsert_company(conn, data["company"], data["company_type"])
            cur = conn.execute(
                "INSERT INTO calls(title, call_date, company_id, transcript) VALUES (?,?,?,?)",
                (title, D(offset), cid, transcript),
            )
            db.save_analysis(conn, cur.lastrowid, CallAnalysis.model_validate(data))


if __name__ == "__main__":
    seed()
    print("Sample data loaded into", db.DB_PATH)
