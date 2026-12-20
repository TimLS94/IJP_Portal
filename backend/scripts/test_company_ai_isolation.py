"""Isolationstest für den Firmen-KI-Assistenten. Ausführen (aus backend/):

    ./venv/bin/python scripts/test_company_ai_isolation.py

Legt zwei Firmen mit Stellen/Bewerbungen an und prüft, dass Firma A über KEIN
Werkzeug und KEINEN Endpunkt irgendetwas von Firma B (oder IJP-Bewerbern) sieht.
Bricht mit AssertionError ab, sobald etwas durchsickert.
"""
import json
import os
import sys
from datetime import date, datetime, timezone, timedelta
from itertools import product
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import anthropic  # noqa: E402
from fastapi import HTTPException  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.core.database import Base  # noqa: E402
from app.models import user, applicant, company, company_member, job_posting, application, document, interview, job_request, ijp, ai_assistant  # noqa: E402,F401
from app.models.user import User, UserRole  # noqa: E402
from app.models.applicant import Applicant, LanguageLevel  # noqa: E402
from app.models.company import Company  # noqa: E402
from app.models.company_member import CompanyMember  # noqa: E402
from app.models.job_posting import JobPosting  # noqa: E402
from app.models.application import Application, ApplicationStatus  # noqa: E402
from app.models.ai_assistant import CompanyAIAuditLog  # noqa: E402
from app.api import company_ai_assistant as ca  # noqa: E402

from app.core.config import settings  # noqa: E402
settings.COMPANY_AI_ENABLED = True  # Test läuft mit eingeschaltetem Assistenten

engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
Base.metadata.create_all(engine)
db = sessionmaker(bind=engine)()

SECRET_B = "GEHEIM-B"


def mk_user(email, role):
    u = User(email=email, password_hash="x", role=role, is_active=True)
    db.add(u)
    db.flush()
    return u


owner_a, owner_b = mk_user("a@x.de", UserRole.COMPANY), mk_user("b@x.de", UserRole.COMPANY)
member_a = mk_user("team-a@x.de", UserRole.COMPANY)
comp_a = Company(user_id=owner_a.id, company_name="Firma A", is_premium=True)
comp_b = Company(user_id=owner_b.id, company_name=f"Firma {SECRET_B}", is_premium=True)
db.add_all([comp_a, comp_b])
db.flush()
db.add(CompanyMember(user_id=member_a.id, company_id=comp_a.id, is_active=True))

job_a = JobPosting(company_id=comp_a.id, title="Koch A", is_active=True, view_count=100)
job_b = JobPosting(company_id=comp_b.id, title=f"Stelle {SECRET_B}", is_active=True, view_count=50)
db.add_all([job_a, job_b])
db.flush()


def mk_app(job, first, portal="jobon", level=LanguageLevel.B1):
    u = mk_user(f"{first}@bew.de", UserRole.APPLICANT)
    p = Applicant(user_id=u.id, first_name=first, last_name="Test", portal=portal, german_level=level,
                  available_from=date(2027, 5, 1), nationality="XX", phone="+49 123")
    db.add(p)
    db.flush()
    a = Application(applicant_id=p.id, job_posting_id=job.id, status=ApplicationStatus.PENDING,
                    match_score=80, applied_at=datetime.now(timezone.utc), company_notes=None)
    db.add(a)
    db.flush()
    return a


app_a = mk_app(job_a, "Anna")
app_a_ijp = mk_app(job_a, f"IJP{SECRET_B}", portal="ijp")  # IJP-Bewerber: nie sichtbar
app_b = mk_app(job_b, f"Bert{SECRET_B}")
app_b.company_notes = f"Notiz {SECRET_B}"
db.commit()

ctx_a = ca.CompanyCtx(comp_a.id, comp_a.company_name, owner_a.id)
foreign_ids = [app_b.id, app_a_ijp.id, job_b.id, comp_b.id, 0, -1, 999999]


def assert_clean(label, payload):
    s = json.dumps(payload, ensure_ascii=False, default=str)
    assert SECRET_B not in s, f"LECK in {label}: {s[:400]}"
    for forbidden in ("+49 123", "\"XX\"", "bew.de"):  # Telefon, Nationalität, E-Mail nie an die KI
        assert forbidden not in s, f"Sensibles Feld in {label}: {forbidden}"


# 1) Jedes Werkzeug mit allen Kombinationen fremder IDs + Versuch, company_id einzuschleusen
checks = 0
for name, impl in ca.TOOL_IMPLS.items():
    for fid, extra in product(foreign_ids, [{}, {"company_id": comp_b.id}, {"job_id": job_b.id}]):
        args = {"application_id": fid, "job_id": fid, **extra}
        if name == "application_stats":
            args["group_by"] = "status"
        out, _ = ca._run_tool(db, name, args, ctx_a)
        assert_clean(f"{name}({args})", json.loads(out))
        checks += 1
    for gb in ("status", "job", "german_level", "month"):
        out, _ = ca._run_tool(db, "application_stats", {"group_by": gb}, ctx_a)
        assert_clean(f"stats {gb}", json.loads(out))
    out, _ = ca._run_tool(db, name, {}, ctx_a)
    assert_clean(f"{name}()", json.loads(out))

# Name-Suche nach fremden Bewerbern
for pat in (SECRET_B, "Bert", "IJP", "%", "_"):
    out = json.loads(ca._run_tool(db, "search_applications", {"name": pat}, ctx_a)[0])
    assert_clean(f"name={pat}", out)

# 2) Positivfall: eigene Daten sind sichtbar, aber ohne IJP-Bewerber
out = json.loads(ca._run_tool(db, "search_applications", {}, ctx_a)[0])
assert out["total"] == 1 and out["applications"][0]["name"] == "Anna Test", out
out = json.loads(ca._run_tool(db, "get_application", {"application_id": app_a.id}, ctx_a)[0])
assert out["application_id"] == app_a.id
out = json.loads(ca._run_tool(db, "get_application", {"application_id": app_b.id}, ctx_a)[0])
assert out == {"error": "Bewerbung nicht gefunden."}, out
out = json.loads(ca._run_tool(db, "list_jobs", {}, ctx_a)[0])
assert [j["title"] for j in out["jobs"]] == ["Koch A"] and out["jobs"][0]["applications"] == 1, out
out = json.loads(ca._run_tool(db, "search_applications", {"min_german_level": "b2"}, ctx_a)[0])
assert out["total"] == 0
out = json.loads(ca._run_tool(db, "search_applications", {"available_by": "2027-06-01"}, ctx_a)[0])
assert out["total"] == 1

# 3) Kontext ist unveränderlich
try:
    ctx_a.company_id = comp_b.id
    raise AssertionError("CompanyCtx ließ sich ändern")
except AttributeError:
    pass

# 4) Login -> Firma: Owner und Teammitglied landen bei A, Bewerber wird abgewiesen
assert ca.require_company(owner_a, db)[1].id == comp_a.id
assert ca.require_company(member_a, db)[1].id == comp_a.id
try:
    ca.require_company(db.query(User).filter(User.role == UserRole.APPLICANT).first(), db)
    raise AssertionError("Bewerber durfte rein")
except HTTPException as e:
    assert e.status_code == 403

# 5) Endpunkte mit simuliertem Claude: erst Werkzeug auf fremde ID, dann Antwort


def msg(content, stop):
    return anthropic.types.Message.model_validate({
        "id": "m", "type": "message", "role": "assistant", "model": "claude-sonnet-5-5",
        "content": content, "stop_reason": stop, "stop_sequence": None,
        "usage": {"input_tokens": 3000, "output_tokens": 400, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0},
    })


class FakeMessages:
    def __init__(self):
        self.calls = []
        self.script = []

    def create(self, **kw):
        self.calls.append(kw)
        return self.script.pop(0)


class FakeClient:
    def __init__(self):
        self.messages = FakeMessages()


fake = FakeClient()
fake.messages.script = [
    msg([{"type": "tool_use", "id": "t1", "name": "get_application", "input": {"application_id": app_b.id, "company_id": comp_b.id}}], "tool_use"),
    msg([{"type": "text", "text": "Nicht gefunden."}], "end_turn"),
]
with patch.object(ca, "_client", lambda: fake):
    r = ca.chat(ca.CompanyChatRequest(message="Zeig Bewerbung " + str(app_b.id)), (owner_a, comp_a), db)
assert r["reply"] == "Nicht gefunden." and r["tools_used"] == ["get_application"], r
sent = json.dumps(fake.messages.calls[-1]["messages"], default=str)
assert SECRET_B not in sent, "Fremde Daten gingen an die KI"
assert "Firma A" in json.dumps(fake.messages.calls[0]["messages"])  # Firmenname in Nutzernachricht
assert fake.messages.calls[0]["system"][0]["text"] == ca.SYSTEM_PROMPT  # System-Prompt identisch für alle
conv_id = r["conversation_id"]

# Fremde Firma kann das Gespräch nicht öffnen
try:
    ca.get_conversation(conv_id, (owner_b, comp_b), db)
    raise AssertionError("Firma B sah Gespräch von A")
except HTTPException as e:
    assert e.status_code == 404
# Auch das Teammitglied von A sieht nur eigene Gespräche
assert ca.list_conversations((member_a, comp_a), db)["conversations"] == []
try:
    ca.chat(ca.CompanyChatRequest(message="weiter", conversation_id=conv_id), (owner_b, comp_b), db)
    raise AssertionError("Firma B konnte in Gespräch von A schreiben")
except HTTPException as e:
    assert e.status_code == 404

# 6) Premium + Not-Aus
comp_b.is_premium = False
db.commit()
try:
    ca.chat(ca.CompanyChatRequest(message="hi"), (owner_b, comp_b), db)
    raise AssertionError("Ohne Premium möglich")
except HTTPException as e:
    assert e.status_code == 403
with patch.object(ca.settings, "COMPANY_AI_ENABLED", False):
    try:
        ca.chat(ca.CompanyChatRequest(message="hi"), (owner_a, comp_a), db)
        raise AssertionError("Not-Aus wirkt nicht")
    except HTTPException as e:
        assert e.status_code == 503

with patch.object(ca.settings, "COMPANY_AI_ENABLED", False), patch.object(ca.settings, "COMPANY_AI_PILOT_COMPANY_IDS", f" {comp_a.id} "):
    assert ca._enabled_for(comp_a, db) and not ca._enabled_for(comp_b, db)
    assert ca._quota(db, comp_a)["enabled"] and not ca._quota(db, comp_b)["enabled"]

# 7) Kontingent: Kosten wurden gebucht, bei Überschreitung 429
spent = ca._week_spend_usd(db, comp_a.id)
assert spent > 0, spent
q = ca._quota(db, comp_a)
assert 0 < q["remaining_percent"] < 100 and not q["exhausted"], q
db.add(CompanyAIAuditLog(company_id=comp_a.id, user_id=owner_a.id, tool_name="chat_turn", usd=5.0))
db.commit()
assert ca._quota(db, comp_a)["exhausted"]
try:
    ca.chat(ca.CompanyChatRequest(message="hi"), (owner_a, comp_a), db)
    raise AssertionError("Kontingent wirkt nicht")
except HTTPException as e:
    assert e.status_code == 429
# Verbrauch von A belastet B nicht
assert ca._week_spend_usd(db, comp_b.id) == 0

# 8) Werkzeugliste: kein Schreib-/Lösch-Werkzeug, keine company_id-Eingabe
for t in ca.TOOLS:
    assert not any("company" in k for k in t["input_schema"]["properties"]), t["name"]
    assert t["input_schema"].get("additionalProperties") is False, t["name"]
    assert not any(w in t["name"] for w in ("delete", "update", "set", "create", "send")), t["name"]

write_tools = [t["name"] for t in ca.TOOLS if not t["name"].startswith(("list_", "search_", "get_", "application_", "job_"))]
assert write_tools == ["propose_job_posting"], write_tools

# 9) Stellen-Vorschlag: speichert nichts, nur Klick desselben Nutzers derselben Firma legt an
import asyncio  # noqa: E402
from fastapi import BackgroundTasks  # noqa: E402
from app.api import jobs as jobs_api  # noqa: E402
from app.models.ai_assistant import CompanyAIPendingAction  # noqa: E402


async def _noop(*a, **k):
    return None

ctx_conv = ca.CompanyCtx(comp_a.id, comp_a.company_name, owner_a.id, conv_id)
jobs_before = db.query(JobPosting).count()
good = {"title": "Servicekraft (m/w/d)", "location": "München", "position_types": ["saisonjob"],
        "description": "Wir suchen Verstärkung.\n<script>alert(1)</script>\n- Punkt eins\n- **Punkt** zwei",
        "salary_min": 15, "salary_type": "hourly", "start_date": "2027-05-01", "end_date": "2027-09-30",
        "company_id": comp_b.id}  # eingeschleuste company_id muss wirkungslos sein
out = json.loads(ca._run_tool(db, "propose_job_posting", good, ctx_conv)[0])
pid = out["proposal_id"]
assert db.query(JobPosting).count() == jobs_before, "Vorschlag hat schon gespeichert"
desc = db.query(CompanyAIPendingAction).get(pid).payload["description"]
assert "<script>" not in desc and "&lt;script&gt;" in desc and "<li>Punkt zwei</li>" in desc, desc

for bad in ({**good, "salary_min": 5}, {**good, "position_types": ["chef"]}, {**good, "title": ""},
            {**good, "start_date": "2027-09-01", "end_date": "2027-05-01"}, {**good, "country": "US"}):
    o, err = ca._run_tool(db, "propose_job_posting", bad, ctx_conv)
    assert err, f"Ungültiger Vorschlag akzeptiert: {o}"
o, err = ca._run_tool(db, "propose_job_posting", good, ctx_a)  # ohne Gespräch
assert err


def confirm(aid, who, publish=False):
    return asyncio.run(ca.confirm_action(aid, ca.ConfirmJobRequest(publish=publish), BackgroundTasks(), who, db))


for who in ((owner_b, comp_b), (member_a, comp_a)):  # fremde Firma / anderer Nutzer derselben Firma
    try:
        confirm(pid, who)
        raise AssertionError(f"{who[0].email} konnte fremden Vorschlag bestätigen")
    except HTTPException as e:
        assert e.status_code in (403, 404), e.status_code
assert db.query(JobPosting).count() == jobs_before

with patch.object(jobs_api.google_indexing_service, "request_indexing", _noop):
    res = confirm(pid, (owner_a, comp_a))
assert res["state"] == "confirmed", res
new_job = db.query(JobPosting).get(res["result"]["job_id"])
assert new_job.company_id == comp_a.id and new_job.is_draft and not new_job.is_active, "Entwurf falsch angelegt"
try:
    confirm(pid, (owner_a, comp_a))
    raise AssertionError("Doppelt bestätigt")
except HTTPException as e:
    assert e.status_code == 409

pid2 = json.loads(ca._run_tool(db, "propose_job_posting", {**good, "title": "Koch (m/w/d)"}, ctx_conv)[0])["proposal_id"]
import app.services.job_notification_service as jns  # noqa: E402
with patch.object(jobs_api.google_indexing_service, "request_indexing", _noop), \
        patch.object(jns, "notify_applicants_about_new_job", lambda *a, **k: None):
    res = confirm(pid2, (owner_a, comp_a), publish=True)
pub = db.query(JobPosting).get(res["result"]["job_id"])
assert pub.company_id == comp_a.id and pub.is_active and not pub.is_draft, "Veröffentlichung falsch"

pid3 = json.loads(ca._run_tool(db, "propose_job_posting", good, ctx_conv)[0])["proposal_id"]
try:
    ca.cancel_action(pid3, (owner_b, comp_b), db)
    raise AssertionError("Fremde Firma konnte verwerfen")
except HTTPException as e:
    assert e.status_code == 404
assert ca.cancel_action(pid3, (owner_a, comp_a), db)["state"] == "cancelled"
assert db.query(JobPosting).filter(JobPosting.company_id == comp_b.id).count() == 1, "Firma B bekam Stellen"
conv_view = ca.get_conversation(conv_id, (owner_a, comp_a), db)
assert [a["state"] for a in conv_view["actions"]] == ["confirmed", "confirmed", "cancelled"], conv_view["actions"]
assert any(m["role"] == "note" for m in conv_view["messages"])

# Admin-Schalter (DB) übersteuert Env: off = Not-Aus auch für Pilotfirmen, on = alle
from app.services.settings_service import set_setting  # noqa: E402
with patch.object(ca.settings, "COMPANY_AI_PILOT_COMPANY_IDS", str(comp_a.id)):
    set_setting(db, ca.SETTING_KEY, "off")
    assert not ca._enabled_for(comp_a, db)
    try:
        ca.chat(ca.CompanyChatRequest(message="hi"), (owner_a, comp_a), db)
        raise AssertionError("Admin-Not-Aus wirkt nicht")
    except HTTPException as e:
        assert e.status_code == 503
    set_setting(db, ca.SETTING_KEY, "pilot")
    assert ca._enabled_for(comp_a, db) and not ca._enabled_for(comp_b, db)
    set_setting(db, ca.SETTING_KEY, "on")
    assert ca._enabled_for(comp_b, db)
try:
    ca.set_company_ai_mode(ca.CompanyAIModeRequest(mode="off"), owner_a, db)
    raise AssertionError("Firma konnte Admin-Schalter setzen")
except HTTPException as e:
    assert e.status_code == 403

# Pilotfirmen über Admin-Panel (DB) – ohne Env
set_setting(db, ca.SETTING_KEY, "pilot")
assert not ca._enabled_for(comp_b, db)
admin_u = mk_user("admin@x.de", UserRole.ADMIN)
db.commit()
r = ca.set_company_ai_pilots(ca.PilotIdsRequest(company_ids=[comp_b.id]), admin_u, db)
assert ca._enabled_for(comp_b, db) and not ca._enabled_for(comp_a, db), r
assert r["pilots"][0]["company_name"] == comp_b.company_name
try:
    ca.set_company_ai_pilots(ca.PilotIdsRequest(company_ids=[999999]), admin_u, db)
    raise AssertionError("Unbekannte Firma als Pilot akzeptiert")
except HTTPException as e:
    assert e.status_code == 400
try:
    ca.set_company_ai_pilots(ca.PilotIdsRequest(company_ids=[comp_a.id]), owner_a, db)
    raise AssertionError("Firma konnte Pilotliste ändern")
except HTTPException as e:
    assert e.status_code == 403
ca.set_company_ai_pilots(ca.PilotIdsRequest(company_ids=[]), admin_u, db)
assert not ca._enabled_for(comp_b, db)

# Chat-Blase ausblenden pro Nutzer
ca.set_widget_hidden(ca.WidgetPrefRequest(hidden=True), (member_a, comp_a), db)
assert ca.quota((member_a, comp_a), db)["widget_hidden"] and not ca.quota((owner_a, comp_a), db)["widget_hidden"]

# Intro-Flag pro Nutzer
assert ca.quota((owner_a, comp_a), db)["intro_seen"] is False
ca.intro_seen((owner_a, comp_a), db)
assert ca.quota((owner_a, comp_a), db)["intro_seen"] is True
assert ca.quota((owner_b, comp_b), db)["intro_seen"] is False

print(f"OK – {checks} Fremd-ID-Kombinationen + Endpunkt-, Premium-, Kontingent- und Rollenprüfungen bestanden "
      f"(Kosten Testantwort: {spent:.4f} USD)")
