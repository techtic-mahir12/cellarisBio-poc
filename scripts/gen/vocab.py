"""Name, title, research and product vocabulary. Everything here is fictional."""

FIRST_NAMES = [
    "Aiden", "Beatrix", "Caspar", "Delia", "Emeric", "Fiona", "Gideon", "Helena", "Ivor", "Janessa",
    "Konrad", "Lucinda", "Magnus", "Nadia", "Osric", "Priya", "Quentin", "Rosalind", "Silas", "Tamsin",
    "Ulrich", "Vera", "Warren", "Ximena", "Yusuf", "Zelda", "Anselm", "Brigid", "Cormac", "Dalia",
    "Evander", "Freya", "Gareth", "Hana", "Ignatius", "Jocelyn", "Kieran", "Leona", "Marcus", "Neve",
    "Otis", "Philippa", "Rafael", "Sabine", "Tobias", "Una", "Viktor", "Wilhelmina", "Xavier", "Yara",
    "Katherine", "Jonathan", "Alexander", "Christopher", "Margaret", "Theodora", "Sebastian", "Benedict",
    "Gabrielle", "Octavia",
]
LAST_NAMES = [
    "Ashgrove", "Brandvold", "Castellan", "Dunmore", "Eastvale", "Fairbourne", "Galloway", "Hartwell",
    "Ingram", "Jessop", "Kestrel", "Lindqvist", "Maddox", "Northcott", "Ostrander", "Pemberton",
    "Quillfeather", "Rosecrans", "Sandoval", "Thackeray", "Underhill", "Valdespino", "Whitlock",
    "Yarrowby", "Zimmermann", "Abernathy", "Blackwood", "Calloway", "Dellacroix", "Ellingham",
    "Fenwick", "Garrity", "Holloway", "Iverson", "Jarvinen", "Kowalczyk", "Lockhart", "Montrose",
    "Nakamura-Reyes", "Oyelaran", "Petrovic", "Rasmussen", "Stanhope", "Tennyson", "Uzoma", "Vanterpool",
    "Wexford", "Xanthos", "Yoshimura", "Zeller", "Aldous", "Bellweather", "Crispin", "Dovercourt",
    "Embers", "Forsythe", "Grimaldi", "Haverford", "Isaksen", "Juniper", "Kilbride", "Lombardi",
    "Mercado", "Nightingale", "Oldfield", "Prescott", "Quantrill", "Radcliffe", "Sutherland", "Trevino",
    "Upshaw", "Vasquez", "Winterbourne", "Yeoman", "Ziegler", "Ashby", "Bannerman", "Chadwick",
    "Drummond", "Elphick", "Falconer", "Gladstone", "Hargreave", "Inglis", "Jocelyn-Marsh", "Keswick",
]
ORG_STEMS = [
    "Halden", "Brightwater", "Corvane", "Dunhollow", "Elmstead", "Fernhaven", "Greywell", "Harrowgate",
    "Ironvale", "Juniperline", "Kingsmere", "Larkspur", "Mirefield", "Northgate", "Oakhurst", "Pinecrest",
    "Quarrystone", "Ravenscar", "Stonebridge", "Thornfield", "Umberlea", "Vinecroft", "Wrenfield",
    "Yewdale", "Zephyrhill", "Ambergate", "Bluecliff", "Cedarmoor", "Driftwood", "Emberlyn", "Foxglove",
    "Glenmora", "Hollowbrook", "Ivybridge", "Jadeport", "Kelpie", "Lochwood", "Marrowfield", "Nettlebed",
    "Orchardlea", "Peatmoss", "Quillon", "Rushmere", "Saltmarsh", "Tidewell", "Upperton", "Velvetleaf",
    "Whinmoor", "Yarrowmere", "Zinnia", "Aspenvale", "Birchcombe", "Coldharbor", "Daleview", "Eskmouth",
    "Fallowfield", "Gorsemere", "Hawksworth", "Inverlea", "Jaspermoor", "Kestrelhill", "Lindenfold",
    "Mossvale", "Nightshade", "Oldmoor", "Parkgate", "Quietwater", "Redwillow", "Silverfen", "Thistledown",
    "Underwood", "Violetbank", "Willowmere", "Yellowstone", "Zenithale", "Alderbrook", "Bramblewick",
    "Copperfield", "Dewmoor", "Eldergrove", "Fieldstone", "Greenholme", "Heatherlea", "Ironwood",
    "Jessamine", "Knollcrest", "Lavender", "Meadowsweet", "Nutfield", "Oatley", "Pollenby", "Quincefield",
    "Rosehaven", "Sagebrook", "Teaselmere", "Ullswater", "Vervain", "Wheatley", "Yarrowdale", "Zeal",
    "Ardmore", "Brackenridge", "Clearwater", "Dovedale", "Everdawn", "Flintlock", "Glimmerton", "Hartsease",
    "Ivorygate", "Jovian", "Kinloch", "Lowemoor", "Millbrook", "Norwick", "Ottermere", "Pennywhistle",
    "Ashmoor", "Briarwood", "Cresthaven", "Dunmere", "Edgewater", "Fernbank", "Glenhollow", "Hazelmere",
    "Ironbridge", "Kittiwake",
]
ORG_SUFFIX = {
    "academic": ["Institute of Molecular Science", "University Laboratory", "Research Centre", "Biosciences Department"],
    "biotech": ["Therapeutics", "Biologics", "Bio", "Discovery Labs"],
    "pharma": ["Pharmaceuticals", "Pharma Group", "Life Sciences"],
    "cro": ["Research Services", "Preclinical Partners", "Contract Sciences"],
}
COUNTRIES = ["US", "UK", "DE", "NL", "CH", "SE", "DK", "FR", "CA", "AU", "JP", "SG"]

# (title, seniority). Seniority is what a recruiter would read from the title; the engine maps it by config.
TITLES = [
    ("Chief Scientific Officer", "executive"), ("VP Research", "executive"), ("Head of Discovery", "director"),
    ("Director of Screening", "director"), ("Principal Investigator", "senior"), ("Professor", "senior"),
    ("Senior Scientist", "senior"), ("Group Leader", "senior"), ("Staff Scientist", "mid"),
    ("Research Scientist", "mid"), ("Postdoctoral Fellow", "junior"), ("Research Associate", "junior"),
    ("Lab Manager", "mid"), ("Procurement Manager", "other"), ("Graduate Student", "junior"),
]
# (research focus, target class, product relevance weight words)
RESEARCH_FOCI = [
    ("GPCR signalling in neurons", "GPCR"), ("kinase inhibitor profiling", "kinase"),
    ("ion channel screening", "ion channel"), ("nuclear receptor pharmacology", "nuclear receptor"),
    ("protease substrate mapping", "protease"), ("membrane transporter assays", "transporter"),
    ("orphan receptor deorphanisation", "GPCR"), ("allosteric modulator discovery", "GPCR"),
    ("kinase selectivity panels", "kinase"), ("ligand-gated channel biophysics", "ion channel"),
    ("fragment-based lead discovery", "kinase"), ("phenotypic screening of cardiac cells", "ion channel"),
    ("antibody-drug target validation", "other"), ("microbiome metabolite sensing", "other"),
]
DEAL_TYPES = ["OTI", "MT_REAGENTS", "MT_SERVICES"]
PRODUCT_NAMES = {"OTI": "OTI", "MT_REAGENTS": "MICRO-TAG® Reagents", "MT_SERVICES": "MICRO-TAG® Services"}
PRODUCT_HINTS = {
    "OTI": ["the OTI platform", "OTI", "your OTI technology"],
    "MT_REAGENTS": ["MICRO-TAG® Reagents", "the MICRO-TAG® reagent kits", "your reagents"],
    "MT_SERVICES": ["MICRO-TAG® Services", "your MICRO-TAG® service offering", "your contract service"],
}
STAGES = ["Leads", "Qualify", "Sign CDA", "Proposal", "Negotiate", "Win", "Lose", "Silent", "Old clients"]
SCANNER_USER_AGENTS = [
    "Mozilla/5.0 (compatible; ProofpointURLDefense/3.1)", "Mimecast-Link-Scanner/2.0",
    "Mozilla/5.0 (compatible; Barracuda-LinkProtect)", "Microsoft-SafeLinks/1.0 (Outlook)",
]
SCANNER_IP_PREFIXES = ["198.51.100.", "203.0.113."]
HUMAN_USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/121.0", "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_2) Safari/17.2",
    "Mozilla/5.0 (X11; Linux x86_64) Firefox/122.0", "Mozilla/5.0 (iPhone; CPU iPhone OS 17_2) Mobile Safari/604",
]
