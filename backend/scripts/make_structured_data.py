"""Derive the structured fictional data used by the live backend from the
existing frontend records in data/mock-rag-response.json (left unchanged).

Writes:
  data/providers.json          directory facts only (no pre-computed costs)
  data/availability.json       open consultation times per provider
  data/member.json             fictional member and plan
  data/policy-parameters.json  cost and referral parameters, each tied to a
                               verbatim quote from a knowledge-base PDF page

Costs shown to members are calculated later from policy-parameters.json and
providers.json, never taken from the mock file or from the LLM.

Run:  .venv\\Scripts\\python backend\\scripts\\make_structured_data.py
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
NOTICE = "Synthetic, fictional data for a UX portfolio prototype. Not real providers, plans, prices or policies."
REFERENCE_TIME = "2026-12-07T08:00:00+05:30"

DIRECTORY_FIELDS = ["id", "name", "initials", "avatarTone", "specialty", "subspecialty", "clinic", "area",
                    "city", "mapPosition", "distanceKm", "network", "referralRequired", "languages", "focusAreas"]


def write(name: str, obj: dict) -> None:
    (DATA / name).write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("wrote", f"data/{name}")


def main() -> None:
    mock = json.loads((DATA / "mock-rag-response.json").read_text(encoding="utf-8"))
    sched = mock["scheduling"]
    providers = []
    for p in mock["providers"]:
        rec = {k: p[k] for k in DIRECTORY_FIELDS if k in p}
        # Listed consultation fee comes from the directory tool result (TOOL-DIR).
        # Only the out-of-network doctor has one in the existing data; in-network
        # visits use the plan copayment instead, so no fee is needed.
        listed = (p.get("costEstimate") or {}).get("listedFee")
        rec["listedConsultationFee"] = listed
        rec["sourceId"] = "TOOL-DIR"
        providers.append(rec)

    write("providers.json", {
        "notice": NOTICE,
        "directoryAsOf": REFERENCE_TIME,
        "searchArea": mock["member"]["searchArea"],
        "searchRadiusKm": 10,
        "providers": providers,
    })
    write("availability.json", {
        "notice": NOTICE + " Showing a time does not hold or reserve it; appointment requests are simulated.",
        "asOf": REFERENCE_TIME,
        "windowStart": sched["windowStart"],
        "windowEnd": sched["windowEnd"],
        "timeZone": sched["timeZone"],
        "timeZoneLabel": sched["timeZoneLabel"],
        "timeZoneName": sched["timeZoneName"],
        "sourceId": "TOOL-SCHED",
        "slots": {p["id"]: p["availability"] for p in mock["providers"]},
    })
    write("member.json", {"notice": NOTICE, **mock["member"]})
    write("policy-parameters.json", {
        "notice": NOTICE,
        "parameters": {
            "inNetworkSpecialistConsultationCovered": {
                "value": True,
                "documentId": "DOC-MBG-2026", "page": 12, "section": "4.2 Specialist consultations",
                "quote": "Consultations with in-network specialists, including cardiology, are covered under the "
                         "outpatient benefit when the member has a valid referral on file.",
            },
            "inNetworkSpecialistCopay": {
                "value": {"amount": 500, "currency": "INR"},
                "documentId": "DOC-CPS-2026", "page": 4, "section": "Table 2 — Outpatient specialist visits",
                "quote": "In-network specialist consultation: ₹500 copayment per visit.",
            },
            "outOfNetworkSpecialistCoinsurance": {
                "value": 0.4,
                "documentId": "DOC-CPS-2026", "page": 4, "section": "Table 2 — Outpatient specialist visits",
                "quote": "Out-of-network specialist consultation: 40% coinsurance after deductible.",
            },
            "deductibleAssumption": {
                "value": "met",
                "documentId": "DOC-CPS-2026", "page": 3, "section": "2. Deductible",
                "quote": "Cost estimates in CareCompass assume that the member's deductible has already been met.",
            },
            "cardiologyReferralRequired": {
                "value": True,
                "documentId": "DOC-RG-2026", "page": 8, "section": "2.1 When a referral is required",
                "quote": "A referral from your primary care physician is required before your first visit to a cardiologist.",
            },
            "referralValidityDays": {
                "value": 90,
                "documentId": "DOC-RG-2026", "page": 8, "section": "2.1 When a referral is required",
                "quote": "Referrals remain valid for 90 days.",
            },
        },
    })


if __name__ == "__main__":
    main()
