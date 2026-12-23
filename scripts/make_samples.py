"""Creates the synthetic PDFs in samples/. The content is invented and is not clinical guidance."""

from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer

FOLDER = Path(__file__).parent.parent / "samples"
FOOTER = "Synthetic sample for software testing. Not clinical guidance."

DOCUMENTS = {
    "sepsis-sop-v1.pdf": (
        "Sepsis Recognition and Escalation SOP",
        [
            ("1. Purpose", "This procedure describes how ward staff recognize possible sepsis and escalate it."),
            (
                "2. Screening",
                "Screen every adult inpatient for sepsis at admission. Repeat the screen every 12 hours.",
            ),
            (
                "3. Escalation",
                "Call the rapid response team within 30 minutes of a positive screen. "
                "Record the time of the call in the patient record.",
            ),
        ],
    ),
    "sepsis-sop-v2.pdf": (
        "Sepsis Recognition and Escalation SOP",
        [
            ("1. Purpose", "This procedure describes how ward staff recognize possible sepsis and escalate it."),
            (
                "2. Screening",
                "Screen every adult inpatient for sepsis at admission. Repeat the screen every 8 hours, and whenever "
                "the early warning score rises by 2 or more points.",
            ),
            (
                "3. Escalation",
                "Call the rapid response team within 15 minutes of a positive screen. "
                "Record the time of the call in the patient record. "
                "If the team has not arrived after 10 minutes, call the on-call intensive care physician.",
            ),
            None,
            (
                "4. Sample collection",
                "Collect blood cultures before the first antibiotic dose whenever this does not delay treatment. "
                "A qualified clinician decides on antibiotic choice and dose.",
            ),
            (
                "5. Documentation",
                "The charge nurse reviews the sepsis log at the end of each shift. "
                "Report any escalation that took longer than 15 minutes to the quality department.",
            ),
        ],
    ),
    "emergency-sepsis-reference.pdf": (
        "Emergency Department Sepsis Quick Reference",
        [
            (
                "1. Escalation",
                "Call the rapid response team within 20 minutes of a positive screen. "
                "Move the patient to a monitored bay.",
            ),
        ],
    ),
    "imaging-prior-authorization-policy.pdf": (
        "Prior Authorization Policy for Advanced Imaging",
        [
            (
                "1. Scope",
                "Prior authorization is required for outpatient MRI, CT and PET scans. "
                "Emergency and inpatient imaging does not need prior authorization.",
            ),
            (
                "2. Required documents",
                "An imaging request must include the clinical indication, relevant examination findings and the "
                "results of earlier imaging. For lumbar spine MRI, include evidence of six weeks of "
                "conservative treatment.",
            ),
            (
                "3. Decision times",
                "Standard requests are decided within 5 business days. Urgent requests are decided within 24 hours.",
            ),
            None,
            (
                "4. Appeals",
                "A denied request can be appealed within 60 days of the decision. "
                "A peer-to-peer review can be requested within 14 days of a denial.",
            ),
        ],
    ),
    "claims-denial-procedure.pdf": (
        "Claims Submission and Denial Management Procedure",
        [
            (
                "1. Submission",
                "Submit clean claims within 90 days of the date of service. "
                "Check eligibility and the authorization number before submission.",
            ),
            (
                "2. Denials",
                "Review each denied claim within 10 business days. Assign a denial reason code and correct errors "
                "before resubmission.",
            ),
            (
                "3. Write-offs",
                "Write-offs above 500 dollars need approval from the billing manager.",
            ),
        ],
    ),
    "hand-hygiene-sop.pdf": (
        "Hand Hygiene SOP",
        [
            (
                "1. When to clean hands",
                "Clean hands before touching a patient, before a clean procedure, after exposure to body fluids, after "
                "touching a patient and after touching patient surroundings.",
            ),
            (
                "2. Technique",
                "Rub hands with alcohol-based hand rub for at least 20 seconds. "
                "Use soap and water when hands are visibly dirty.",
            ),
            (
                "3. Audits",
                "Infection control audits hand hygiene in each ward every month. "
                "A ward that scores below 85 percent repeats the training.",
            ),
        ],
    ),
}


def footer(canvas, document):
    canvas.setFont("Helvetica", 8)
    canvas.drawString(72, 40, FOOTER)


def main() -> None:
    styles = getSampleStyleSheet()
    FOLDER.mkdir(exist_ok=True)
    for name, (title, sections) in DOCUMENTS.items():
        story = [Paragraph(title, styles["Title"]), Spacer(1, 12)]
        for section in sections:
            if section is None:
                story.append(PageBreak())
                continue
            heading, body = section
            story += [Paragraph(heading, styles["Heading2"]), Paragraph(body, styles["BodyText"]), Spacer(1, 8)]
        # invariant makes the output identical on every run, so Git shows no false changes.
        pdf = SimpleDocTemplate(str(FOLDER / name), pagesize=A4, title=title, invariant=1)
        pdf.build(story, onFirstPage=footer, onLaterPages=footer)
        print(f"created samples/{name}")


if __name__ == "__main__":
    main()
