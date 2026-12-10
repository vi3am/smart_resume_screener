import pytest

from app.schemas.resume import ResumeSkillsUpdate
from app.services.scoring import match_skills
from app.services.skill_dictionary import canonical_skill, extract_skills, normalize_skill_list


def test_aliases_are_canonicalized_case_insensitively_and_deduplicated():
    assert normalize_skill_list([" js ", "JavaScript", "POSTGRES", "PostgreSQL"]) == [
        "JavaScript",
        "PostgreSQL",
    ]


def test_dictionary_uses_whole_terms_and_ignores_generic_soft_skills_in_prose():
    skills = extract_skills(
        "Experience\nBuilt JavaScript tools and used GitHub daily. "
        "Communication with stakeholders was important."
    )
    assert skills == ["JavaScript"]


def test_skill_section_accepts_custom_terms_and_normalizes_known_aliases():
    skills = extract_skills(
        "Technical Skills\njs, JavaScript, PostgreSQL, Cloud Security\nEducation\nBSc"
    )
    assert skills == ["JavaScript", "PostgreSQL", "Cloud Security"]


def test_skill_section_stops_at_resume_section_headings():
    assert extract_skills(
        "Skills\nPython\nProfessional Summary\nCloud Security"
    ) == ["Python"]


def test_skill_update_accepts_empty_list_and_rejects_invalid_entries():
    assert ResumeSkillsUpdate(skills=[]).skills == []
    assert ResumeSkillsUpdate(skills=["JS", " JavaScript "]).skills == ["JavaScript"]
    with pytest.raises(ValueError):
        ResumeSkillsUpdate(skills=[" "])
    with pytest.raises(ValueError):
        ResumeSkillsUpdate(skills=["x" * 81])
    with pytest.raises(ValueError):
        ResumeSkillsUpdate(skills=["Python"] * 51)


def test_nodejs_is_recognized_without_false_javascript_match():
    prose_skills = extract_skills(
        "Experience\nBuilt backend APIs with Node.js and deployed them with Docker."
    )
    assert prose_skills == ["Node.js", "Docker"]

    section_skills = extract_skills("Skills\nNode.js, NodeJS, Node")
    assert section_skills == ["Node.js"]


def test_html5_and_css3_normalize_to_canonical_skills_without_duplicates():
    assert extract_skills("Experience\nBuilt responsive interfaces using HTML5 and CSS3.") == [
        "HTML",
        "CSS",
    ]
    assert extract_skills("Skills\nHTML5, CSS3, HTML, CSS") == ["HTML", "CSS"]

    matched, missing = match_skills(["HTML", "CSS"], "Experience\nSemantic HTML5/CSS3 layouts.")
    assert matched == ["HTML", "CSS"]
    assert missing == []


def test_k8s_normalizes_to_canonical_kubernetes():
    assert canonical_skill("k8s") == "Kubernetes"
    assert extract_skills("Experience\nOperated production workloads on K8s and Docker.") == [
        "Docker",
        "Kubernetes",
    ]
    assert extract_skills("Skills\nK8s, Kubernetes") == ["Kubernetes"]


def test_cpp_csharp_and_dotnet_remain_distinguishable_and_preserve_symbols():
    assert extract_skills("Experience\nBuilt low-latency trading engines in C++.") == ["C++"]
    assert extract_skills("Experience\nBuilt enterprise APIs in C#/.NET and DotNet.") == [
        "C#",
        ".NET",
    ]
    assert extract_skills("Skills\nC++, C#, .NET") == ["C++", "C#", ".NET"]


def test_reactjs_normalizes_to_react_without_duplicates_or_false_javascript():
    assert canonical_skill("React.js") == "React"
    assert canonical_skill("ReactJS") == "React"
    assert extract_skills("Experience\nBuilt single-page apps with React.js and TypeScript.") == [
        "TypeScript",
        "React",
    ]
    assert extract_skills("Skills\nReact.js, ReactJS, React") == ["React"]


def test_common_backend_and_database_stack_skills_are_extracted_and_normalized():
    text = (
        "Experience\n"
        "Developed APIs with FastAPI and Django using PostgreSQL, MySQL, and "
        "Microsoft SQL Server (MSSQL). Packaged services with Docker on Amazon Web Services. "
        "Frontend code used JS and TS."
    )
    extracted = extract_skills(text)
    for expected in (
        "JavaScript",
        "TypeScript",
        "PostgreSQL",
        "MySQL",
        "Microsoft SQL Server",
        "Docker",
        "AWS",
        "FastAPI",
        "Django",
    ):
        assert expected in extracted


def test_alphanumeric_custom_skills_and_blank_line_inside_skill_section():
    skills = extract_skills(
        "Technical Skills\n"
        "OAuth2, AWS S3, Vue 3, HTTP/2\n"
        "\n"
        "Kubernetes, Redis\n"
        "Experience\n"
        "Built microservices."
    )
    assert "OAuth2" in skills
    assert "AWS S3" in skills
    assert "Vue 3" in skills
    assert "HTTP/2" in skills
    assert "Kubernetes" in skills
    assert "Redis" in skills


def test_file_extensions_and_other_js_frameworks_do_not_produce_false_js_or_ts():
    text = (
        "Experience\n"
        "Updated index.js, styles.css, index.html, and config.ts for Next.js and Vue.js projects."
    )
    assert extract_skills(text) == []


def test_unrelated_substrings_domains_and_ordinary_words_do_not_match():
    text = (
        "Experience\n"
        "Traversed every node in a binary tree; strive to excel at reactive communication; "
        "managed GitHub repositories and digital assets; net worth calculator at "
        "https://example.net and alice@company.net; rejected C+++, C##, C#dev, and C++foo."
    )
    assert extract_skills(text) == []


def test_ordinary_punctuation_numbers_and_unrelated_abbreviations_do_not_become_skills():
    skills_from_section = extract_skills(
        "Skills\n---, ..., 2020-2024, 12345, (notes), [draft], C++, .NET"
    )
    assert skills_from_section == ["C++", ".NET"]

    skills_from_prose = extract_skills(
        "Experience\nMeasured 500 ml samples and 20 ms latency; reviewed js and ts notes "
        "with AS and MS codes."
    )
    assert skills_from_prose == []


def test_multiple_skill_sections_are_all_captured():
    skills = extract_skills(
        "Technical Skills\nPython\n"
        "Experience\nBackend Developer 2022 - 2024\n"
        "Soft Skills\nCommunication, Leadership"
    )
    assert skills == ["Python", "Communication", "Leadership"]


def test_known_skills_are_retained_when_more_than_50_custom_skills_exist():
    custom_items = ", ".join(f"CustomTool{i}" for i in range(55))
    text = (
        f"Technical Skills\n{custom_items}\n"
        "Experience\nBuilt backend APIs with Python and Docker."
    )
    skills = extract_skills(text)
    assert len(skills) == 50
    assert "Python" in skills
    assert "Docker" in skills


def test_skill_section_does_not_truncate_on_category_prefixes_or_soft_skill_phrases():
    skills = extract_skills(
        "Skills\n"
        "Languages & Frameworks: Python, FastAPI, CustomFrameworkXYZ\n"
        "Detail Oriented, CustomSkillABC\n"
        "Work Ethic, SQL\n"
        "Relevant Experience\n"
        "InternalOnlyTool 2022 - 2024\n"
    )
    for expected in ("Python", "FastAPI", "CustomFrameworkXYZ", "Detail Oriented", "CustomSkillABC", "Work Ethic", "SQL"):
        assert expected in skills
    assert "InternalOnlyTool" not in skills


def test_skill_section_stops_at_empty_colon_heading_and_parenthetical_heading():
    skills = extract_skills(
        "Skills\n"
        "Python\n"
        "Languages:\n"
        "CustomIgnoredLanguage\n"
        "Work Experience (2020-2024)\n"
        "CustomIgnoredTool"
    )
    assert skills == ["Python"]


def test_prose_negation_filtering_excludes_disclaimed_skills_while_keeping_contrast_and_idioms():
    negated = (
        "Summary\n"
        "Non-technical manager; has never built software, SQL queries, PostgreSQL schemas, "
        "Docker containers, REST API services, or Machine Learning models, and has no hands-on "
        "Python or Git experience."
    )
    assert extract_skills(negated) == []

    contrast = (
        "Experience\n"
        "Never used Java or Docker, but built Python REST API services with PostgreSQL. "
        "Achieved zero downtime migrations with no errors, not only FastAPI endpoints "
        "but also React dashboards. No longer using PHP, now writing TypeScript."
    )
    extracted = extract_skills(contrast)
    for expected in ("Python", "REST API", "PostgreSQL", "FastAPI", "React", "TypeScript"):
        assert expected in extracted
    assert "Java" not in extracted
    assert "Docker" not in extracted

    later_positive = (
        "Experience\n"
        "No experience with Docker in 2020. Built and shipped Docker containers in 2023."
    )
    assert extract_skills(later_positive) == ["Docker"]

    assert extract_skills("Skills\nNo Python, Python\nExperience\nNothing") == ["Python"]


def test_it_support_data_and_qa_aliases_normalize_without_prose_false_positives():
    paraphrased = (
        "Experience\n"
        "Diagnosed hardware faults (Fault Diagnosis) on Windows 11 laptops and MS Office. "
        "Handled LAN/Wi-Fi Administration, Jira Service Desk tickets, and End-User Helpdesk support. "
        "Wrote Automated Testing suites, Data Cleaning jobs, Data Visualization reports, and Statistics checks."
    )
    extracted = extract_skills(paraphrased)
    for expected in (
        "Troubleshooting",
        "Windows",
        "Microsoft Office",
        "Networking",
        "Ticketing",
        "Customer Support",
        "Automated Testing",
        "Data Cleaning",
        "Data Visualization",
        "Statistics",
    ):
        assert expected in extracted

    assert extract_skills("Experience\nCleaned shop windows and opened windows every morning.") == []


def test_spaced_headings_language_skill_boundary_wrapped_items_and_lorem_filtering():
    cv_text = (
        "S K I L L S :\n"
        "• Mobile & Frontend: Flutter, React Native, Tailwind\n"
        "CSS, React Js, HTML5\n"
        "• Backend: Firebase (Auth, Firestore,\n"
        "Storage), MySQL\n"
        "• Creative Strategy\n"
        "Development\n"
        "Technical Skill\n"
        "Data Analysis\n"
        "Soft Skill\n"
        "Teamwork\n"
        "Computer Skill\n"
        "MS Office\n"
        "Language Skill\n"
        "Khmer (Native), English\n"
        "E D U C A T I O N :\n"
        "Bachelor of IT\n"
        "Soft skills\n"
        "Lorem ipsum dolor sit amet, consectetur adipiscing elit, sed do eiusmod tempor.\n"
        "Leadership\n"
    )
    extracted = extract_skills(cv_text)
    for expected in (
        "Flutter",
        "React Native",
        "Tailwind CSS",
        "React",
        "HTML",
        "Firebase",
        "Auth",
        "Firestore",
        "Storage",
        "MySQL",
        "Creative Strategy Development",
        "Data Analysis",
        "Teamwork",
        "Microsoft Office",
        "Leadership",
    ):
        assert expected in extracted
    assert canonical_skill("React Js") == "React"
    for unexpected in ("Khmer", "Bachelor of IT", "Lorem ipsum"):
        assert unexpected not in extracted


def test_canva_bullet_glyphs_and_dual_tab_skill_headings():
    text = (
        "Education\n"
        "Master | Borcelle University\n"
        "Soft skills\tHard skills\n"
        "● Brand Strategy\n"
        "■ Campaign Analytics\n"
        "▸ SEO Copywriting\n"
        "\uf0b7 Market Research\n"
        "Lorem ipsum dolor sit amet, consectetur adipiscing elit.\n"
        "Languages\tReferences\n"
        "English (Fluent)\n"
    )
    extracted = extract_skills(text)
    for expected in (
        "Brand Strategy",
        "Campaign Analytics",
        "SEO Copywriting",
        "Market Research",
    ):
        assert expected in extracted
    assert "English" not in extracted
    assert not any("lorem" in s.lower() for s in extracted)


def test_inline_tab_skills_and_interior_and_skills():
    jonas_text = (
        "EDUCATION\tBSc Architecture\n"
        "SKILLS\tArchitectural Design\tBIM Coordination\n"
        "Revit\tBuilding Regulations\n"
        "Graphic and Web Design\tImport and Export Documentation\n"
        "CERTIFICATIONS\tRevit Certified Professional, 2023\n"
        "Clinical Experience\n"
        "Nurse | Sep 2025 - Present\n"
    )
    extracted = extract_skills(jonas_text)
    for expected in (
        "Architectural Design",
        "BIM Coordination",
        "Revit",
        "Building Regulations",
        "Graphic and Web Design",
        "Import and Export Documentation",
    ):
        assert expected in extracted
    assert "Revit Certified Professional" not in extracted


def test_expanded_infrastructure_and_modern_stack_aliases():
    text = (
        "Experience\n"
        "Built GraphQL and SQLAlchemy services backed by Redis, MongoDB, SQLite, and Apache Kafka. "
        "Automated Playwright and Selenium checks in GitHub Actions CI/CD pipelines deployed with Terraform "
        "to Google Cloud Platform and Microsoft Azure on Ubuntu Linux containers. "
        "Frontend bundled with Vite and TailwindCSS."
    )
    extracted = extract_skills(text)
    for expected in (
        "GraphQL",
        "SQLAlchemy",
        "Redis",
        "MongoDB",
        "SQLite",
        "Kafka",
        "Playwright",
        "Selenium",
        "GitHub Actions",
        "CI/CD",
        "Terraform",
        "GCP",
        "Azure",
        "Linux",
        "Vite",
        "Tailwind CSS",
    ):
        assert expected in extracted

    # Bare GitHub must still NOT match Git or GitHub Actions.
    assert extract_skills("Experience\nManaged GitHub repositories for team projects.") == []


def test_section_boundaries_guest_experience_certifications_training_and_projects_education():
    text = (
        "SKILLS\n"
        "Operations management\n"
        "Guest experience\n"
        "Budget control\n"
        "Revenue management\n"
        "CERTIFICATIONS AND TRAINING\n"
        "DipIFR\n"
        "Xero Certified Advisor\n"
        "PROJECTS AND EDUCATION\n"
        "Store expansion DCF\n"
        "BSc Finance\n"
    )
    assert extract_skills(text) == [
        "Operations management",
        "Guest experience",
        "Budget control",
        "Revenue management",
    ]


def test_wrapped_skill_lines_soft_skill_prose_proficiency_parens_and_oxford_and():
    text = (
        "Technical Skills\n"
        "Programming and Frameworks: Python, FastAPI, REST API design, CRUD\n"
        "operations\n"
        "Testing and Debugging: Unit testing, error tracing, test-\n"
        "driven habits\n"
        "Data: Python, SQL, HTML, and CustomTool\n"
        "Spreadsheets: Microsoft Excel (advanced)\n"
        "Soft Skills\n"
        "Problem solving: Diagnoses frontend, backend, and deployment issues methodically.\n"
        "Experimentation: Designs controlled experiments, documents assumptions, and collaborates with product managers and QA specialists.\n"
        "Languages\n"
        "French B1\n"
        "Education\n"
        "BSc Computer Science\n"
    )
    extracted = extract_skills(text)
    for expected in (
        "Python",
        "FastAPI",
        "REST API design",
        "CRUD operations",
        "Automated Testing",
        "error tracing",
        "test-driven habits",
        "SQL",
        "HTML",
        "CustomTool",
        "Excel",
        "Problem Solving",
        "Experimentation",
    ):
        assert expected in extracted
    for unexpected in (
        "advanced",
        "French B1",
        "Diagnoses frontend",
        "backend",
        "deployment",
        "Designs controlled experiments",
        "documents assumptions",
        "product managers",
        "QA specialists",
    ):
        assert unexpected not in extracted

    # Plain 1-per-line lowercase skill lists must still stay separate
    assert extract_skills("Skills\npython\ndocker\nredis\n") == ["Python", "Docker", "Redis"]

    # Firebase (Auth, Firestore, Storage) must still keep sub-skills
    fb = extract_skills("Skills\nFirebase (Auth, Firestore, Storage)\n")
    for expected in ("Firebase", "Auth", "Firestore", "Storage"):
        assert expected in fb


def test_prose_false_positive_guards_for_illustrator_networking_and_customer_support():
    false_positives = (
        "Summary\n"
        "Designer and illustrator working on books and posters.\n"
        "Experience\n"
        "Social media manager | Networking Company, S.L. | 2019 - 2021\n"
        "Attended networking events and built predictive modeling workflows for customer support teams.\n"
    )
    assert extract_skills(false_positives) == []

    genuine = (
        "Experience\n"
        "Created vector graphics in Adobe Illustrator.\n"
        "Configured Computer Networking, Handled Networking, Ticketing, and Customer Support requests.\n"
    )
    extracted = extract_skills(genuine)
    for expected in ("Adobe Illustrator", "Networking", "Ticketing", "Customer Support"):
        assert expected in extracted





