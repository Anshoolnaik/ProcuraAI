"""Static, entirely fictional demo data. Company and person names are invented; email domains use
the reserved example.com namespace so nothing here can reach a real mailbox."""

DEMO_PASSWORD = "Demo@1234"

# Policy parameters live in organization.settings so later phases can check them in code
# (deterministic), while the policy *documents* state the same rules in prose for RAG citations.
ORGS = [
    {
        "slug": "vantora",
        "name": "Vantora Precision Works",
        "industry": "precision engineering",
        "domain": "vantora.example.com",
        "settings": {
            "policy": {
                "min_quotes_above": 500000, "min_quotes": 3,
                "director_approval_above": 2000000,
                "min_payment_days": 30, "max_advance_pct": 20, "min_warranty_months": 12,
                "max_delivery_days_urgent": 10,
            },
            "recommendation_weights": {
                "cost": 0.40, "delivery": 0.20, "payment_terms": 0.10,
                "availability": 0.10, "performance": 0.20,
            },
        },
        "departments": ["Production", "Maintenance", "Quality", "IT", "Tooling"],
        "people": {
            "org_admin": [("Meera Kulkarni", None)],
            "procurement_manager": [("Arjun Rao", "Procurement"), ("Leena Thomas", "Procurement")],
            "approver": [("Vikram Sethi", "Finance"), ("Nisha Gupta", "Operations")],
            "employee": [("Rahul Menon", "Production"), ("Sana Qureshi", "Maintenance"),
                         ("Karan Pillai", "IT")],
        },
        "items": [
            ("Carbide CNC turning inserts", "box", 4200, "tooling", 0.18),
            ("Deep groove ball bearing 6205", "unit", 310, "bearings", 0.18),
            ("EN8 steel round bar 40mm", "metre", 520, "raw-materials", 0.18),
            ("Hydraulic oil ISO VG 68", "litre", 185, "lubricants", 0.18),
            ("Cut-resistant safety gloves", "pair", 240, "safety", 0.12),
            ("Digital vernier caliper 150mm", "unit", 3800, "metrology", 0.18),
            ("Business laptop 14-inch", "unit", 68000, "it-hardware", 0.18),
            ("Coolant concentrate", "litre", 420, "lubricants", 0.18),
        ],
        "suppliers": [
            ("Bharat Toolcraft Supplies", ["tooling", "metrology"]),
            ("Sundaram Bearings & Drives", ["bearings"]),
            ("Konark Steel Traders", ["raw-materials"]),
            ("Lubrimax Industrial Oils", ["lubricants"]),
            ("Shieldline Safety Gear", ["safety"]),
            ("Precisa Metrology Instruments", ["metrology", "tooling"]),
            ("Nexabyte IT Solutions", ["it-hardware"]),
            ("Zentrix Industrial Supplies", ["tooling", "bearings", "lubricants"]),
            ("Allied Engineering Stores", ["bearings", "safety", "raw-materials"]),
            ("Orion Cutting Tools", ["tooling"]),
        ],
    },
    {
        "slug": "kestrel",
        "name": "Kestrel Agro Foods",
        "industry": "food processing",
        "domain": "kestrel.example.com",
        "settings": {
            "policy": {
                "min_quotes_above": 300000, "min_quotes": 3,
                "director_approval_above": 1500000,
                "min_payment_days": 45, "max_advance_pct": 10, "min_warranty_months": 12,
                "max_delivery_days_urgent": 7,
            },
            "recommendation_weights": {
                "cost": 0.35, "delivery": 0.30, "payment_terms": 0.10,
                "availability": 0.10, "performance": 0.15,
            },
        },
        "departments": ["Processing", "Packaging", "Quality Assurance", "Warehouse", "Admin"],
        "people": {
            "org_admin": [("Farhan Siddiqui", None)],
            "procurement_manager": [("Priya Nair", "Procurement"), ("Gaurav Bhatt", "Procurement")],
            "approver": [("Anita Desai", "Finance"), ("Rohan Kapoor", "Plant Head")],
            "employee": [("Divya Iyer", "Packaging"), ("Imran Shaikh", "Warehouse"),
                         ("Pooja Reddy", "Quality Assurance")],
        },
        "items": [
            ("BOPP packaging film 25 micron", "kg", 165, "packaging", 0.18),
            ("Corrugated shipping cartons 5-ply", "unit", 38, "packaging", 0.12),
            ("Food-grade sanitizer concentrate", "litre", 290, "hygiene", 0.18),
            ("Stainless steel storage tank 500L", "unit", 145000, "equipment", 0.18),
            ("Nitrile food-handling gloves", "box", 520, "hygiene", 0.12),
            ("Pallet racking bay", "unit", 21000, "warehouse", 0.18),
            ("Cold-chain temperature loggers", "unit", 2600, "equipment", 0.18),
            ("Label printer ribbons", "roll", 450, "packaging", 0.18),
        ],
        "suppliers": [
            ("Polyfilm Packaging Co", ["packaging"]),
            ("Cartonex Board Mills", ["packaging"]),
            ("Hygienix Chemicals", ["hygiene"]),
            ("SteelForm Process Equipment", ["equipment"]),
            ("CleanHands Disposables", ["hygiene"]),
            ("RackRight Storage Systems", ["warehouse"]),
            ("ColdTrace Instruments", ["equipment"]),
            ("LabelPoint Consumables", ["packaging"]),
            ("FreshPack Solutions", ["packaging", "hygiene"]),
            ("Agrimach Equipment Traders", ["equipment", "warehouse"]),
        ],
    },
    {
        "slug": "orbisa",
        "name": "Orbisa MedTech",
        "industry": "medical devices",
        "domain": "orbisa.example.com",
        "settings": {
            "policy": {
                "min_quotes_above": 250000, "min_quotes": 3,
                "director_approval_above": 1000000,
                "min_payment_days": 30, "max_advance_pct": 0, "min_warranty_months": 24,
                "max_delivery_days_urgent": 14,
            },
            "recommendation_weights": {
                "cost": 0.30, "delivery": 0.15, "payment_terms": 0.10,
                "availability": 0.15, "performance": 0.30,
            },
        },
        "departments": ["R&D", "Manufacturing", "Regulatory", "Cleanroom Ops", "IT"],
        "people": {
            "org_admin": [("Sophia Fernandes", None)],
            "procurement_manager": [("Aditya Joshi", "Procurement"), ("Kavya Menon", "Procurement")],
            "approver": [("Harish Chandra", "Finance"), ("Ritu Malhotra", "Quality Head")],
            "employee": [("Neel Banerjee", "R&D"), ("Tara Dsouza", "Cleanroom Ops"),
                         ("Yash Agarwal", "Manufacturing")],
        },
        "items": [
            ("Medical-grade polycarbonate resin", "kg", 640, "polymers", 0.12),
            ("Sterilization pouches 90x230mm", "box", 980, "consumables", 0.12),
            ("Cleanroom coveralls ISO 7", "unit", 1150, "cleanroom", 0.12),
            ("Calibration service - torque testers", "service", 18500, "services", 0.18),
            ("Precision syringe pump module", "unit", 42000, "components", 0.12),
            ("Nitrile cleanroom gloves", "box", 760, "cleanroom", 0.12),
            ("Engineering workstation", "unit", 115000, "it-hardware", 0.18),
            ("Biocompatible silicone tubing", "metre", 95, "polymers", 0.12),
        ],
        "suppliers": [
            ("Polymedix Resins", ["polymers"]),
            ("SteriSure Packaging", ["consumables"]),
            ("PureZone Cleanroom Supplies", ["cleanroom"]),
            ("CalibreTech Services", ["services"]),
            ("Fluidix Components", ["components"]),
            ("MediGlove Industries", ["cleanroom", "consumables"]),
            ("Quantix Computing", ["it-hardware"]),
            ("Silicona Medical Polymers", ["polymers"]),
            ("BioPrime Lab Supplies", ["consumables", "components"]),
            ("Meridian Validation Labs", ["services"]),
        ],
    },
]

SUPER_ADMIN = ("Platform Administrator", "superadmin@procura.example.com")

PAYMENT_TERMS = [("Net 15", 15), ("Net 30", 30), ("Net 45", 45), ("Net 60", 60),
                 ("50% advance, balance Net 30", 0)]

WARRANTIES = ["6 months", "12 months", "18 months", "24 months", "36 months"]

PR_TITLES = [
    "Quarterly replenishment: {item}",
    "{item} for {dept}",
    "Urgent: {item} shortage",
    "Annual requirement - {item}",
    "{item} for new line commissioning",
    "Replacement stock: {item}",
]
