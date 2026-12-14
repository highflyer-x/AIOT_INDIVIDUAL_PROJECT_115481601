"""Create a messy demo "Downloads" folder to try the organizer safely.

The files are generated here, with a tiny built-in PDF writer, so the demo needs no
extra libraries and never touches your real files. The ten files match the example in
the project presentation: vague names, one exact duplicate and one scanned PDF.
"""

from __future__ import annotations

from pathlib import Path

DEMO_FOLDER_NAME = "demo_downloads"


def _pdf_string(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def build_pdf(pages: list[list[str] | None], font_size: int = 12) -> bytes:
    """Build a small, valid PDF.

    Each page is a list of text lines; ``None`` makes an image-like page with no text
    layer, which is what a scanned document looks like to the organizer.
    """
    objects: list[bytes] = [b"", b""]  # 1: catalog, 2: page tree (filled in at the end)
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    font_id = len(objects)
    page_ids: list[int] = []

    for lines in pages:
        if lines is None:
            # Grey blocks only: looks like a scan, but there is no text to extract.
            stream = b"0.82 g\n72 640 468 90 re f\n72 420 468 180 re f\n72 260 300 120 re f"
        else:
            commands = ["BT", f"/F1 {font_size} Tf", f"{font_size * 1.45:.1f} TL", "72 740 Td"]
            commands += [f"({_pdf_string(line)}) Tj T*" for line in lines]
            commands.append("ET")
            stream = "\n".join(commands).encode("cp1252", errors="replace")
        objects.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
        content_id = len(objects)
        objects.append(
            (
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                f"/Resources << /Font << /F1 {font_id} 0 R >> >> /Contents {content_id} 0 R >>"
            ).encode()
        )
        page_ids.append(len(objects))

    objects[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
    kids = " ".join(f"{page_id} 0 R" for page_id in page_ids)
    objects[1] = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode()

    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets: list[int] = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref_at = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_at}\n%%EOF\n".encode()
    return bytes(out)


INVOICE_LINES = [
    "Greenview Student Hostel",
    "Invoice INV-2291",
    "Invoice date: 01 November 2026",
    "Description: Hostel fee, November 2026",
    "Amount due: $420.00",
    "Due date: 30 November 2026",
    "Please pay by bank transfer.",
]

# (file name, content). PDF content is a list of pages; TXT content is a string.
DEMO_FILES: list[tuple[str, object]] = [
    (
        "download_27.pdf",
        [
            [
                "MKT 201 - Principles of Marketing",
                "Assignment 2: Market Segmentation Report",
                "",
                "Deadline: 15 November 2026, 11:59 pm",
                "Submit a 1,500-word report on the market segments of a brand of your choice.",
                "Marking rubric: analysis 40%, evidence 30%, structure 20%, referencing 10%.",
            ]
        ],
    ),
    (
        "download_28.pdf",
        [
            [
                "CS 210 - Data Structures",
                "Lecture 7: Binary Search Trees",
                "Week 7 slides",
                "Topics: insertion, deletion, tree traversal and balancing.",
            ]
        ],
    ),
    ("scan0004.pdf", [None]),
    (
        "document (3).pdf",
        [
            [
                "Summer Internship Application Form",
                "Campus Career Centre",
                "Applicant name: ______________________",
                "Programme of study: __________________",
                "Preferred start date: June 2027",
                "Please attach your resume and a cover letter.",
                "Signature: ___________________________",
            ]
        ],
    ),
    ("invoice.pdf", [INVOICE_LINES]),
    ("invoice (1).pdf", [INVOICE_LINES]),  # byte-for-byte copy of invoice.pdf
    (
        "notes.txt",
        (
            "Statistics 101 - Week 6 Lecture Notes\n\n"
            "Topic: Hypothesis testing\n"
            "- Null vs alternative hypothesis\n"
            "- p-values and the significance level (alpha = 0.05)\n"
            "- Type I and Type II errors\n\n"
            "Exam tip: practise questions 4-9 from chapter 8.\n"
        ),
    ),
    (
        "Untitled-2.txt",
        (
            "Group Project Meeting Notes\n"
            "Date: 3 November 2026\n"
            "Attendees: Priya, Daniel, Mei\n\n"
            "Actions: Daniel drafts the survey by 8 November; Mei books the lab.\n"
        ),
    ),
    (
        "lecture_FINAL_v2.pdf",
        [
            [
                "Computer Networks - Lecture 9",
                "Routing Algorithms: Distance Vector and Link State",
                "Reading: Kurose and Ross, chapter 5",
            ]
        ],
    ),
    (
        "Order_83621.pdf",
        [
            [
                "TechMart Online - Order Receipt",
                "Order number: 83621",
                "Order date: 02 October 2026",
                "Item: 65W USB-C Laptop Charger",
                "Total paid: $39.99",
                "Thank you for shopping with us.",
            ]
        ],
    ),
]


def make_demo_folder(path: str | Path) -> list[Path]:
    """Create the demo files in ``path`` (a new or empty folder). Returns the files created.

    Refuses to use a folder that already contains files, so it can never mix demo files
    into real ones or overwrite anything.
    """
    folder = Path(path).expanduser()
    if folder.exists():
        if not folder.is_dir():
            raise NotADirectoryError(f"{folder} exists and is not a folder")
        if any(folder.iterdir()):
            raise FileExistsError(f"{folder} is not empty. Choose a new or empty folder for the demo.")
    folder.mkdir(parents=True, exist_ok=True)

    created: list[Path] = []
    for name, content in DEMO_FILES:
        target = folder / name
        if isinstance(content, str):
            target.write_text(content, encoding="utf-8", newline="\n")
        else:
            target.write_bytes(build_pdf(content))  # type: ignore[arg-type]
        created.append(target)
    return created
