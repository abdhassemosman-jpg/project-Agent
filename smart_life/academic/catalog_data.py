"""Course catalog and study plans, transcribed from the Student Guide (pages 47-69).

Pure data, no logic. Each course is (code, name, credit_hours, prerequisites).
Listed prerequisites are all required (AND). Codes are copied exactly as printed; the one
deliberate fix is "CS227" -> "CSC227" (the guide prints "CS227" as the prerequisite of the
graduation projects, but the only matching course is CSC227).

Placeholder slots such as "GENXXX" / "AIEXX" are modelled as elective slots, not courses.
The guide does not list university-elective (GEN) courses, so they are modelled as two generic
placeholder courses (GENEL1, GENEL2) in the "GEN" pool.
"""

from __future__ import annotations

COURSES: tuple[tuple[str, str, int, tuple[str, ...]], ...] = (
    # ---- Level 1 (p.47-48)
    ("GEN002", "English (1)", 2, ()),
    ("BAS112", "Calculus", 3, ()),
    ("BAS113", "Linear Algebra", 3, ()),
    ("BAS114", "Physics", 3, ()),
    ("GEN001", "Information Technology", 2, ()),
    ("CSC115", "Introduction to Computer Systems", 2, ()),
    ("BAS116", "Basic Electricity & Electronics", 3, ()),
    ("GEN101", "English (2)", 2, ("GEN002",)),
    ("BAS123", "Probability and Statistics", 3, ("BAS113",)),
    ("CSC124", "Structural Programming", 3, ("CSC115",)),
    ("CSC125", "Database Management Systems", 3, ()),
    ("BAS126", "Discrete Structures", 3, ("BAS113",)),
    ("AI127", "Introduction to Artificial Intelligence", 3, ()),
    # ---- Level 2 (p.49-50)
    ("CSC222", "Algorithms and Data Structure", 2, ("BAS113",)),
    ("BAS221", "Modeling and Simulation", 3, ("CSC124",)),
    ("CSC214", "Computer Networks and Data Communication", 3, ("CSC115",)),
    ("CSC223", "Computer Architecture", 3, ("CSC115",)),
    ("AI216", "Machine Learning and Pattern Recognition", 3, ("AI127",)),
    ("AI215", "Digital Logic Design", 3, ("BAS116",)),
    ("CSC213", "Data Mining and Exploration", 3, ("CSC222",)),
    ("AI224", "Artificial Intelligence Programming Languages", 3, ("AI127",)),
    ("AI225", "Processing Formal and Natural Languages", 3, ("AI216",)),
    ("CSC227", "Work-based Professional Project", 6, ("CSC124", "CSC125")),
    # ---- Level 3-4 shared between programs (p.53-68)
    ("BAS212", "Operations Research", 2, ("BAS123",)),
    ("CSC322", "Cloud Architecture and Computing", 3, ("CSC223",)),
    ("GEN211", "Intellectual Property", 2, ()),
    ("CSC311", "Big Data Analytics", 3, ("CSC125", "CSC322")),
    ("CSC312", "Computer Security and Cryptography", 3, ("CSC214", "GEN211")),
    ("CSC313", "Computer Graphics and Vision", 3, ("BAS113",)),
    ("AI314", "Agent Based Systems", 2, ("BAS221",)),
    ("AI315", "Computational Cognitive Science", 3, ("BAS221",)),
    ("AI323", "Computational Neuroscience", 2, ("AI216",)),
    ("AI324", "Automated Reasoning", 3, ("AI314",)),
    ("AI325", "Human Computer Interaction", 3, ("AI225",)),
    ("AI326", "Embedded Systems and Automation", 3, ("AI314",)),
    ("AI414", "Cyber-Physical Systems", 3, ("AI326", "CSC312")),
    ("AI424", "Deep Learning", 3, ("AI216",)),
    # ---- AI program (p.53-57)
    ("AI411", "Principles and Design of IoT Systems", 3, ("AI326", "AI216")),
    ("AI412", "Theory of Automata and Formal Languages", 3, ("AI225",)),
    ("AI413", "Interactive Systems Design", 3, ("AI225",)),
    ("AI415", "Graduation Project in AI (I)", 3, ("CSC227",)),
    ("AI421", "Data Center Virtualization", 2, ("CSC322",)),
    ("AI422", "Embedded and Real Time Operating Systems", 3, ("AI326",)),
    ("AI423", "Wireless Sensor Protocols and Programming", 3, ("AI314", "AI412")),
    ("AI425", "Graduation Project in AI (II)", 3, ("AI415",)),
    ("AIE31", "Fog Computing", 3, ("CSC322",)),
    ("AIE32", "Virtual Environment", 3, ("AI411",)),
    ("AIE431", "Cloud Storage Infrastructure", 3, ("CSC322",)),
    ("AIE42", "Software Architecture and Interoperability", 3, ("AI411", "CSC223")),
    ("AIE44", "Cloud Strategy Planning and Management", 3, ("CSC322",)),
    ("AIE45", "New Trends in IoT", 3, ("CSC322",)),
    ("AIE46", "New Trends in AI", 3, ("CSC322",)),
    # ---- Bioinformatics program (p.59-63)
    ("BIO314", "Introduction to Bioinformatics", 2, ("CSC115",)),
    ("BIO312", "Biological Data Base", 3, ("CSC125",)),
    ("BIO315", "Molecular and Cell Biology", 3, ()),
    ("BIO321", "Basic and Population Genetics", 2, ("BIO315",)),
    ("BIO322", "Biochemistry", 3, ("BIO312",)),
    ("BIO325", "Computational Biology", 3, ("BIO315",)),
    ("BIO324", "Bioinformatics Programming", 3, ("CSC124",)),
    ("BIO411", "Genetic Engineering", 3, ("BIO321",)),
    ("BIO413", "Biological Sequence Analysis", 3, ("BIO315",)),
    ("BIO414", "Genomics and Proteomics", 3, ("BIO315",)),
    ("BIO415", "Graduation Project in Bioinformatics (1)", 3, ("CSC227",)),
    ("BIO421", "Basic Modeling in Biotechnology", 3, ("AI215", "BIO411")),
    ("BIO422", "Computational Gene Finding and Genome Assembly", 3, ("BIO414",)),
    ("BIO423", "Biometrics", 3, ("BIO315",)),
    ("BIO425", "Graduation Project in Bioinformatics (II)", 3, ("BIO415",)),
    ("BIOE31", "Methods and Applications of Molecular Modeling", 3, ("BIO411",)),
    ("BIOE42", "Multicellular Life", 3, ("BIO414",)),
    ("BIOE44", "Recombinant DNA Techniques", 3, ("BIO414",)),
    ("BIOE46", "New Trends in Bio-Informatics", 3, ("BIO414",)),
    # ---- Cyber Security program (p.65-69)
    ("SEC411", "Foundations of Cyber Security", 3, ("CSC312",)),
    ("SEC412", "Cyber Incident Response and Computer Network Forensics", 3, ("CSC312",)),
    ("SEC413", "Network Visualization and Vulnerability Detection", 2, ("CSC312",)),
    ("SEC415", "Graduation Project in Cyber Security (I)", 3, ("CSC227",)),
    ("SEC421", "Secure Systems Architecture", 3, ("SEC411",)),
    ("SEC422", "Cyber Security Risk Management", 3, ("SEC411",)),
    ("SEC423", "Verification of Formal Reactive Systems", 3, ("SEC413",)),
    ("SEC424", "Digital Forensics", 3, ("SEC412",)),
    ("SEC425", "Graduation Project in Cyber Security (II)", 3, ("SEC415",)),
    ("SECE32", "Ethical Hacking", 3, ("SEC412",)),
    ("SECE43", "Virtualization and Cloud Security", 3, ("CSC322",)),
    ("SECE44", "Cyber Criminology", 3, ("SEC411",)),
    ("SECE45", "Enterprise Security and Information Assurance", 3, ("CSC312",)),
    ("SECE46", "Systems Administration and Network Services", 3, ("CSC214",)),
    ("SECE47", "Cyber Intelligence", 3, ("SEC412",)),
    ("SEC48", "New Trends on Cyber Security", 3, ("SEC412",)),
    # ---- University electives: the guide lists no codes, so two generic placeholders let the
    # student record whichever approved course they took (2 hours each).
    ("GENEL1", "University Elective 1 (any approved course)", 2, ()),
    ("GENEL2", "University Elective 2 (any approved course)", 2, ()),
)

# A plan slot is a course code, or ("pool", label, credits) for an elective placeholder.
Slot = str | tuple[str, str, int]

UE1: Slot = ("GEN", "University Elective 1", 2)
UE2: Slot = ("GEN", "University Elective 2", 2)

# (level, semester) -> slots. Levels 1-2 are common to every program (p.31).
COMMON_PLAN: dict[tuple[int, int], tuple[Slot, ...]] = {
    (1, 1): ("GEN002", "BAS112", "BAS113", "BAS114", "GEN001", "CSC115", "BAS116"),
    (1, 2): ("GEN101", "BAS123", "CSC124", "CSC125", "BAS126", "AI127"),
    (2, 1): ("CSC222", "BAS221", "CSC214", "CSC223", "AI216", "AI215"),
    (2, 2): ("CSC213", UE1, "AI224", "AI225", "CSC227"),
}

PROGRAM_PLANS: dict[str, dict[tuple[int, int], tuple[Slot, ...]]] = {
    "AI": {
        (3, 1): ("CSC313", "BAS212", "CSC322", "GEN211", "AI314", "AI315", ("AI", "Elective in AI (1)", 3)),
        (3, 2): (UE2, "AI324", "AI325", "AI326", "AI323", "CSC311"),
        (4, 1): ("AI411", "AI412", "AI413", "AI414", "AI415", ("AI", "Elective in AI (2)", 3)),
        (4, 2): ("AI421", "AI422", "AI423", "AI424", "AI425", ("AI", "Elective in AI (3)", 3)),
    },
    "BIO": {
        (3, 1): ("CSC322", "BAS212", "BIO314", "GEN211", "BIO312", "BIO315", UE2),
        (3, 2): ("BIO321", "AI323", "BIO322", "CSC311", "BIO325", ("BIO", "Elective in Bioinformatics (1)", 3)),
        (4, 1): ("BIO411", "BIO413", "BIO414", "BIO324", "BIO415", ("BIO", "Elective in Bioinformatics (2)", 3)),
        (4, 2): ("BIO421", "BIO423", "BIO422", "AI424", "BIO425", ("BIO", "Elective in Bioinformatics (3)", 3)),
    },
    "SEC": {
        (3, 1): ("CSC312", "BAS212", "CSC322", "GEN211", "AI314", "AI315", UE2),
        (3, 2): ("CSC311", "AI323", "AI324", "AI325", "AI326", ("SEC", "Elective in Cyber Security (1)", 3)),
        (4, 1): ("SEC411", "SEC412", "SEC413", "AI414", "SEC415", ("SEC", "Elective in Cyber Security (2)", 3)),
        (4, 2): ("SEC421", "SEC422", "SEC423", "SEC424", "SEC425", ("SEC", "Elective in Cyber Security (3)", 3)),
    },
}

PROGRAM_NAMES = {
    "AI": "Artificial Intelligence",
    "BIO": "Bioinformatics",
    "SEC": "Cyber Security",
}

# Student picks 3 courses (9 hours) from each pool (p.57, 63, 69).
ELECTIVE_POOLS: dict[str, dict[str, tuple[str, ...]]] = {
    "AI": {
        "AI": ("AIE31", "AIE32", "SEC422", "AIE431", "AIE42", "AIE44", "AIE45", "AIE46"),
        "GEN": ("GENEL1", "GENEL2"),
    },
    "BIO": {
        "BIO": ("CSC312", "AI315", "BIOE31", "BIOE42", "BIOE44", "BIOE46"),
        "GEN": ("GENEL1", "GENEL2"),
    },
    "SEC": {
        "SEC": ("AIE31", "SECE32", "SECE43", "SECE44", "SECE45", "SECE46", "SECE47", "SEC48"),
        "GEN": ("GENEL1", "GENEL2"),
    },
}

# (project I, project II) per program.
GRADUATION_PROJECTS = {
    "AI": ("AI415", "AI425"),
    "BIO": ("BIO415", "BIO425"),
    "SEC": ("SEC415", "SEC425"),
}

# Credit hours printed as "Total" under each semester table, for transcription checks.
PRINTED_TERM_TOTALS: dict[str, dict[tuple[int, int], int]] = {
    "AI": {(1, 1): 18, (1, 2): 17, (2, 1): 17, (2, 2): 17, (3, 1): 18, (3, 2): 16, (4, 1): 18, (4, 2): 17},
    "BIO": {(1, 1): 18, (1, 2): 17, (2, 1): 17, (2, 2): 17, (3, 1): 17, (3, 2): 16, (4, 1): 18, (4, 2): 18},
    "SEC": {(1, 1): 18, (1, 2): 17, (2, 1): 17, (2, 2): 17, (3, 1): 17, (3, 2): 17, (4, 1): 17, (4, 2): 18},
}
