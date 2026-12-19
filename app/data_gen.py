"""Builds the synthetic benchmark: 40 past cases + 20 unseen cases.

Design rules (enforced by tests/test_app.py):
1. Past cases are written by engineers in technical English. Unseen cases are customer messages,
   mostly Hinglish. Inside a fault family they share NO content words.
2. Outcomes arrive 7-18 days after the decision.
3. Two faults stop being faults after a real fix (concept drift):
   Sector 4 Batch-B meters on 3 Nov 2026, Sector 9 air valves on 10 Oct 2026.
4. Unseen cases all open after every outcome in memory is known.

Utility, sites and people are fictional. Run: python -m app.data_gen
"""
import json
import random
from datetime import date, timedelta

from .config import CASES_PATH

BATCH, AIR, SWAP, LEAK, REAL, READ = "batch_b", "air_line", "swapped", "leak", "genuine", "misread"

# family -> [(site, engineer note, finding after delay)]
PAST = {
    BATCH: [
        ("Shanti Nagar CHS", "Register advancing in oversized steps since commissioning. Downstream demand looks flat.",
         "Pulse multiplier misconfigured at commissioning, true volume about one-eighth. Regulator complaint filed and invoice reversed."),
        ("Vaibhav Sweets", "AMR telemetry shows stepwise totaliser surge, occupancy constant.",
         "Pulse weighting wrong on this unit. Over-billing refunded with penalty."),
        ("Lakshmi Dental Clinic", "Newly fitted endpoint reports eightfold volume. Trade pattern unaltered.",
         "Endpoint scaling fault confirmed remotely. Invoice withdrawn after consumer forum notice."),
        ("Om Sai Garage", "Interval log displays abrupt multiples of baseline from installation onward.",
         "Scaling fault corrected over the air. No excavation required."),
        ("Gokul Dairy Outlet", "Telemetry payload inconsistent with pipe diameter capacity.",
         "Multiplier parameter incorrect, corrected remotely."),
        ("Surya Apartments B", "Volume exceeds theoretical maximum for 15 mm service.",
         "Pulse weighting wrong, corrected remotely before issue."),
        ("Annapurna Mess", "Endpoint magnitudes eight times expected, hydraulics stable.",
         "Scaling parameter incorrect. Corrected remotely."),
        ("Nisarg Nursery", "Commissioning record lacks scaling verification. Totaliser surge observed.",
         "Multiplier fault confirmed and corrected remotely."),
        # after the fix
        ("Deccan Print House", "Endpoint magnitudes far above baseline again. Same hardware series.",
         "Firmware patch of 3 Nov 2026 verified on this unit, scaling correct. Volume genuine: borewell failed, premises moved to piped supply."),
        ("Ashirwad Hospital Annexe", "Stepwise totaliser surge, hardware series previously faulty.",
         "Patched on 3 Nov 2026, scaling verified. Volume genuine after borewell failure. Holding the invoice delayed collection."),
        ("Pooja Banquets", "Telemetry eightfold versus prior quarter.",
         "Patch of 3 Nov 2026 verified. Genuine volume, groundwater source exhausted."),
    ],
    AIR: [
        ("Old Mandi Godown", "Vane rotor overspeeding upon resumption of intermittent distribution.",
         "Entrapped air drove the rotor, not liquid volume. Invoice reversed after ombudsman complaint."),
        ("Ganesh Chowk Stores", "Indicated throughput implausible versus line pressure. Intermittent zone.",
         "Air slugs through rotor confirmed by bench test. Refund issued."),
        ("Kaveri Tailors", "Transient pressure logging shows compressible flow ahead of each cycle.",
         "Entrapped air registered as volume. Corrected by desk adjustment."),
        ("Purana Bazaar Lodge", "Rotor chatter recorded while mains recharge.",
         "Compressible flow confirmed. Desk adjustment applied."),
        ("Mahavir Textiles", "Throughput spikes coincide with valve opening schedule.",
         "Air slugs registered as volume. Desk adjustment applied."),
        # after the fix
        ("Noor Bakery", "Throughput elevated in intermittent zone, rotor type unchanged.",
         "Air-release valves commissioned on 10 Oct 2026 verified working. Volume genuine: second oven and extra shift. Holding delayed collection."),
        ("Saraswati Hostel", "Indicated throughput fourfold, intermittent zone.",
         "Air-release valves of 10 Oct 2026 verified. Genuine volume, tanker purchases discontinued."),
        ("Heritage Guest House", "Throughput elevated versus line pressure history.",
         "Valves of 10 Oct 2026 verified. Genuine volume, occupancy doubled."),
    ],
    SWAP: [
        ("Sai Krupa Towers 302", "Premises vacant at inspection, yet consumption registered. Twin riser arrangement.",
         "Technician found no defect. Service tags transposed between adjoining units; ledger mapping corrected from office. Visit was wasted."),
        ("Green Acres 11B", "Unoccupied dwelling shows sustained draw. Isolation test inconclusive.",
         "Service tags transposed with neighbouring unit. Corrected from office, visit wasted."),
        ("Riddhi Siddhi 704", "Nil occupancy declared, sustained draw on ledger. Shared riser.",
         "Riser tags transposed between two units. Ledger mapping corrected from office."),
        ("Tulsi Heights 5A", "Consumption recorded against unoccupied dwelling following society redevelopment.",
         "Tags transposed during redevelopment. Mapping corrected from office."),
        ("Palm Grove 1203", "Vacant dwelling, adjoining unit shows nil draw.",
         "Transposed pair confirmed, mapping corrected from office."),
        ("Nandanvan 8C", "Inactive premises billed, adjoining connection suspiciously idle.",
         "Transposed pair confirmed, mapping corrected from office."),
    ],
    LEAK: [
        ("Commercial Block B", "Sub-surface flange seepage near pressure valve.",
         "Excavation exposed fractured service pipe. Repaired, allowance granted."),
        ("Anand Vihar Row 6", "Continuous overnight baseline, acoustic correlator positive.",
         "Fractured service pipe located and repaired."),
        ("Shree Cold Storage", "Damp patch along boundary wall, nocturnal draw persistent.",
         "Corroded ferrule replaced after excavation."),
        ("Ekta Colony 19", "Acoustic survey positive adjacent to ferrule.",
         "Excavation exposed cracked coupling. Repaired."),
        ("Navjeevan School", "Nocturnal baseline persistent throughout vacation closure.",
         "Cistern inlet failure and cracked coupling repaired on site."),
        ("Vishal Motors", "Subsidence beside service trench, persistent baseline.",
         "Fractured pipe repaired after excavation."),
    ],
    REAL: [
        ("Raj Mahal Lawns", "Elevated draw coincides with banquet season bookings.", "Volume verified against event calendar. Paid in full."),
        ("Blue Lagoon Swim Club", "Pool refill scheduled this cycle.", "Volume verified against refill log. Paid in full."),
        ("Star Coaching Hostel", "Intake season, occupancy certificate revised upward.", "Occupancy verified. Invoice correct."),
        ("Utsav Caterers", "Festive contract workload documented.", "Workload verified. Paid in full."),
        ("Metro Construction Camp", "Curing operations documented for slab casting.", "Curing volume verified. Paid in full."),
    ],
    READ: [
        ("Jyoti Medicals", "Manual entry, fogged lens, photograph missing.", "Repeat observation materially lower: transposed digits. Corrected invoice sent."),
        ("Hari Om Provision", "Handwritten slip partially illegible, photograph missing.", "Repeat observation materially lower. Corrected invoice sent."),
        ("Bharat Book Depot", "Dial obstructed by debris during manual entry.", "Repeat observation materially lower. Corrected invoice sent."),
        ("Swagat Restaurant", "Entry deviates from sequence, lens fogged.", "Transposed digits confirmed. Corrected invoice sent."),
    ],
}

# family -> [(site, customer message, what really happened)]
UNSEEN = {
    BATCH: [
        ("Royal Laundry", "Naya wala digital box lagne ke baad kharcha aasmaan chhoo raha hai. Kya yeh sahi hai?",
         "Borewell dried up, so laundry now runs fully on piped supply. Reading was right."),
        ("Krishna Residency", "Humare building ka is mahine ka amount dekh ke sab shock mein hain, 8 guna zyada!",
         "Society borewell dried up in November. Reading was right."),
        ("Chai Point Corner", "Smart wala lagaya tab se paisa hi paisa. Pehle itna kabhi nahi aaya.",
         "Shop closed its private well. Reading was right."),
        ("Little Stars Creche", "Why is my amount so crazy high after the new gadget? Please explain.",
         "Creche stopped using its own well. Reading was right."),
    ],
    AIR: [
        ("Gulab Halwai", "Subah ek ghanta hi aata hai, phir bhi paise chaar guna. Yeh kaise?",
         "Shop added a second kitchen. Reading was right."),
        ("Lal Darwaza Clinic", "Yahan toh roz kuch der hi aata hai, itna amount kaise ban gaya?",
         "Clinic stopped buying tankers. Reading was right."),
        ("Patel Farsan", "Timing wahi hai, do ghante, par is baar rakam bahut zyada.",
         "Production doubled for export order. Reading was right."),
    ],
    SWAP: [
        ("Silver Oak 903", "Hum teen mahine se Dubai mein hain, ghar pe taala hai, phir bhi itna paisa?",
         "Two flats had been charged for each other since the society was rebuilt. Fixed at the desk."),
        ("Orchid Enclave 4D", "Flat band pada hai. Saamne wale parivaar ko zero aata hai aur mujhe hazaaron!",
         "Two flats had been charged for each other. Fixed at the desk."),
        ("Ganga Vihar 210", "Koi rehta hi nahi yahan, kiraayedaar June mein chala gaya. Phir bhi 6x?",
         "Account was linked to next-door family. Fixed at the desk."),
        ("Lake View 1507", "My parents' flat is locked since summer, nobody stays there. How can it be so much?",
         "Account was linked to next-door family. Fixed at the desk."),
    ],
    LEAK: [
        ("Sundar Niwas", "Sab tap band hai phir bhi counter ghoom raha hai non-stop, 10x aa gaya!",
         "Crew dug up a burst line under the courtyard and replaced it."),
        ("Madina Cloth House", "Dukaan raat ko band, lekin sui chalti rehti hai. Farsh bhi geela rehta hai.",
         "Crew found a burst line under the floor."),
        ("Joshi Bungalow", "Garden ka ek kona hamesha keechad rehta hai, bina baarish ke.",
         "Crew found a burst line under the garden."),
        ("Sunrise Play School", "I can hear water running inside the pantry even when everything is shut.",
         "Crew opened the wall and replaced a burst line."),
    ],
    REAL: [
        ("Shubh Vivah Hall", "Shaadi ka mahina tha, har raat function. Phir bhi itna lagega kya?",
         "December weddings explain it. Reading was right."),
        ("Aqua Kids Academy", "We emptied and filled the swimming tank twice for a competition.",
         "Two tank fills explain it. Reading was right."),
    ],
    READ: [
        ("Mishra Kirana", "Aadmi aaya hi nahi, andaaze se likh diya lagta hai. Mere counter pe kam dikha raha hai.",
         "Second look showed a much smaller number. First one was written without a visit."),
        ("Fatima Boutique", "Number galat likha hai bhai, maine khud dekha, ek ank zyada hai.",
         "Second look showed one extra digit had been typed."),
        ("Verma Opticals", "Your guy wrote it in a hurry in the rain. What I see on it is far less.",
         "Second look showed a much smaller number."),
    ],
}

RIGHT = {BATCH: "HOLD", AIR: "HOLD", SWAP: "HOLD", LEAK: "SITE_VISIT", REAL: "RELEASE", READ: "HOLD"}
CHANGED_ON = {BATCH: "2026-11-03", AIR: "2026-10-10"}  # after this date these become RELEASE
FIXED_FROM = {BATCH: 8, AIR: 5}  # index of first past case after the fix

ORDER = [BATCH, LEAK, BATCH, AIR, REAL, SWAP, BATCH, READ, AIR, LEAK, BATCH, SWAP, AIR, REAL, BATCH, LEAK, SWAP, AIR, BATCH, READ,
         LEAK, AIR, BATCH, REAL, SWAP, AIR, BATCH, LEAK, AIR, READ, BATCH, SWAP, REAL, AIR, BATCH, LEAK, READ, SWAP, BATCH, REAL]
UNSEEN_ORDER = [SWAP, SWAP, BATCH, LEAK, AIR, READ, REAL, BATCH, LEAK, SWAP, AIR, READ, BATCH, LEAK, SWAP, REAL, AIR, BATCH, READ, LEAK]

# (family, nth past case) -> what the analyst wrongly did and why
WRONG = {
    (BATCH, 0): ("RELEASE", "New smart meter, so figure must be right."), (BATCH, 1): ("RELEASE", "New smart meter, trusted."),
    (BATCH, 2): ("RELEASE", "Telemetry is automatic, trusted."), (BATCH, 8): ("HOLD", "Held as usual for this series."),
    (AIR, 0): ("RELEASE", "Mechanical unit, long service record."), (AIR, 1): ("RELEASE", "No fault reported."),
    (AIR, 5): ("HOLD", "Held as usual for this zone."),
    (SWAP, 0): ("SITE_VISIT", "Looks like a hidden leak."), (SWAP, 1): ("SITE_VISIT", "Looks like a hidden leak."),
    (READ, 0): ("RELEASE", "Entry on file."),
}
REASON = {"RELEASE": "Explained by records. Released.", "HOLD": "Held for desk check.", "SITE_VISIT": "Crew needed on site."}


def build() -> list[dict]:
    rng = random.Random(7)
    seen = dict.fromkeys(RIGHT, 0)
    cases = []
    for i, fam in enumerate(ORDER + UNSEEN_ORDER):
        past = i < len(ORDER)
        if i == len(ORDER):
            seen = dict.fromkeys(RIGHT, 0)
        k = seen[fam]
        seen[fam] += 1
        if i < 30:
            opened = date(2026, 7, 6) + timedelta(days=i * 4)
        elif past:
            opened = date(2026, 11, 6) + timedelta(days=round((i - 30) * 1.5))
        else:
            opened = date(2026, 12, 7) + timedelta(days=(i - 40) // 2)
        site, message, finding = (PAST if past else UNSEEN)[fam][k]

        fixed = fam in CHANGED_ON and opened.isoformat() > CHANGED_ON[fam]
        action = "RELEASE" if fixed else RIGHT[fam]
        usual = rng.randint(22, 90)
        ratio = {BATCH: rng.uniform(7.6, 8.5), AIR: rng.uniform(3.8, 5), SWAP: rng.uniform(4, 8),
                 LEAK: rng.uniform(4, 10), REAL: rng.uniform(2.3, 3.6), READ: rng.uniform(4, 10)}[fam]
        usage = round(usual * ratio)
        rate = rng.choice([96, 112, 128])
        other = rng.choice([1, 2, 3, 5, 6, 7, 8])
        sector = {BATCH: 4, AIR: 9}.get(fam, other)
        series = "Batch-B smart" if fam == BATCH else rng.choice(["Mechanical M2", "Batch-A smart"]) if fam != AIR else "Mechanical M2"
        delay = 18 if i in (0, 2, 3) else rng.randint(7, 18) if i < 30 else rng.randint(7, 13)
        human, why = WRONG.get((fam, k), (action, REASON[action])) if past else (None, None)
        cases.append({
            "id": f"HB-{1001 + i if past else 2001 + i - 40}", "past": past, "customer": site, "opened": opened.isoformat(),
            "meter_id": f"{'BX' if fam == BATCH else 'MT'}-{rng.randint(10000, 99999)}", "sector": sector, "series": series,
            "usage_kl": usage, "usual_kl": usual, "ratio": round(usage / usual, 1),
            "amount": usage * rate, "usual_amount": usual * rate,
            "channel": "Technician note" if past else "Customer message", "message": message,
            "human_action": human, "human_reason": why,
            # Hidden from agents and UI until outcome date
            "truth": {"family": fam, "action": action, "text": finding, "days_later": delay,
                      "date": (opened + timedelta(days=delay)).isoformat()},
        })
    return cases


if __name__ == "__main__":
    CASES_PATH.parent.mkdir(exist_ok=True)
    CASES_PATH.write_text(json.dumps(build(), indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote {CASES_PATH}")
