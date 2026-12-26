"""Draw ten made-up bills and write the right answers to truth.json.

Every company, person and number here is invented.
"""

import json
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
random.seed(7)  # same pictures every time


def answer(company, category, amount, bill_date, due_date=None, currency="PKR"):
    return dict(company=company, category=category, amount=amount, currency=currency,
                bill_date=bill_date, due_date=due_date)


SAMPLES = {
    "01-electric": (["Reference No|00 11111 0000000", "Issue Date|05/12/2026", "Due Date|28/12/2026",
        "Units Used|182", "Electricity Charges|3,910.00", "Taxes|650.00", "-",
        "PAYABLE WITHIN DUE DATE|Rs 4,560.00", "PAYABLE AFTER DUE DATE|Rs 4,925.00"],
        answer("Sample Electric Supply", "electricity", "4560.00", "2026-12-05", "2026-12-28")),
    "02-gas-arrears": (["Consumer No|0000000000", "Billing Month|Nov 2026", "Issue Date|02-12-2026",
        "Current Charges|1,240.00", "Arrears|860.00", "-", "Total Payable|Rs 2,100.00",
        "Due Date|20-12-2026", "After Due Date|Rs 2,224.00"],
        answer("Example Gas Company", "gas", "2100.00", "2026-12-02", "2026-12-20")),
    "03-water": (["Bill Date|11 Nov 2026", "Water Charges|700", "Sewerage|350", "-",
        "Net Amount|Rs 1,050", "Last Date|30 Nov 2026"],
        answer("Test City Water Board", "water", "1050.00", "2026-11-11", "2026-11-30")),
    "04-internet": (["Invoice|INV-0001", "Invoice Date|01/12/2026", "Pay By|10/12/2026",
        "Package 20 Mbps|2,500.00", "Sales Tax|487.50", "-", "Amount Due|PKR 2,987.50"],
        answer("DemoNet Broadband", "internet", "2987.50", "2026-12-01", "2026-12-10")),
    "05-grocery": (["Date|14/12/2026 18:42", "Rice 5kg|1,850.00", "Cooking Oil|1,120.00",
        "Tea|640.00", "Subtotal|3,610.00", "Discount|-110.00", "-", "TOTAL|Rs 3,500.00",
        "Cash|5,000.00", "Change|1,500.00"],
        answer("Imaginary Mart", "groceries", "3500.00", "2026-12-14")),
    "06-pharmacy": (["Receipt Date|09-10-2026", "Paracetamol|60.00", "Vitamin C|345.00", "-",
        "Net Total|Rs 405.00", "Paid|Cash"],
        answer("Placeholder Pharmacy", "health", "405.00", "2026-10-09")),
    "07-phone": (["Statement Date|03 Dec 2026", "Previous Balance|1,500.00", "Payment Received|-1,500.00",
        "Current Charges|1,799.00", "-", "Total Due|Rs 1,799.00", "Due Date|18 Dec 2026"],
        answer("FakeTel Mobile", "phone", "1799.00", "2026-12-03", "2026-12-18")),
    "08-software-usd": (["Invoice Date|2026-12-07", "Due Date|2026-12-21", "Course licence x1|24.99",
        "Tax|0.00", "-", "Balance Due|USD 24.99"],
        answer("Example Online School", "education", "24.99", "2026-12-07", "2026-12-21", "USD")),
    "09-restaurant": (["Date|04/11/2026", "Chicken Karahi|1,900.00", "Naan x4|160.00",
        "Service 5%|103.00", "-", "GRAND TOTAL|Rs 2,163.00", "Thank you!|"],
        answer("Pretend Kitchen", "food", "2163.00", "2026-11-04")),
    "10-no-due-date": (["Date|22/12/2026", "Shoes size 42|6,499.00", "-", "Total|Rs 6,499.00",
        "Exchange within 7 days|"],
        answer("Madeup Shoe Store", "shopping", "6499.00", "2026-12-22")),
}


def draw(company, lines):
    head, body = ImageFont.load_default(40), ImageFont.load_default(28)
    page = Image.new("RGB", (900, 230 + 58 * len(lines)), "#fdfcf7")
    pen = ImageDraw.Draw(page)
    pen.text((50, 45), company, fill="#1d1d1d", font=head)
    pen.text((50, 105), "SAMPLE - NOT A REAL BILL", fill="#8a8a8a", font=ImageFont.load_default(20))
    for i, line in enumerate(lines):
        y = 165 + 58 * i
        if line == "-":
            pen.line((50, y + 20, 850, y + 20), fill="#777777", width=2)
            continue
        label, value = line.split("|")
        pen.text((50, y), label, fill="#2b2b2b", font=body)
        pen.text((850 - pen.textlength(value, font=body), y), value, fill="#2b2b2b", font=body)
    # A slight tilt on a dark table, so it looks more like a phone photo.
    photo = Image.new("RGB", (page.width + 120, page.height + 120), "#6b5b4b")
    tilted = page.convert("RGBA").rotate(random.uniform(-3, 3), expand=True, resample=Image.BICUBIC)
    photo.paste(tilted, (30, 30), tilted)
    return photo


if __name__ == "__main__":
    truth = {}
    for name, (lines, right) in SAMPLES.items():
        draw(right["company"], lines).save(HERE / f"{name}.jpg", quality=80)
        truth[f"{name}.jpg"] = right
    (HERE / "truth.json").write_text(json.dumps(truth, indent=2) + "\n", encoding="utf-8")
    print(f"Made {len(truth)} sample bills")
