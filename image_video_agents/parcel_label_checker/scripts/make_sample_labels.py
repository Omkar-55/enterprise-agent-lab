"""Generate synthetic shipping-label photos and a dispatch manifest. Every name, address and number is made up.

python scripts/make_sample_labels.py
"""
from __future__ import annotations

import csv
import random
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from label_agent.checks import s10_check_digit  # noqa: E402

F = "/usr/share/fonts/truetype/dejavu/DejaVuSans{}.ttf"


def font(size, bold=False, mono=False):
    p = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf" if mono else F.format("-Bold" if bold else "")
    return ImageFont.truetype(p, size) if Path(p).exists() else ImageFont.load_default()


def awb(serial: str) -> str:
    return f"SX{serial}{s10_check_digit(serial)}IN"


def label(p: dict, seed: int) -> Image.Image:
    rnd = random.Random(seed)
    W, H = 600, 860
    lab = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(lab)
    d.rectangle((6, 6, W - 7, H - 7), outline="black", width=4)
    d.text((24, 22), "SWIFTLINE EXPRESS", font=font(34, True), fill="black")
    d.text((24, 66), "Standard · Prepaid", font=font(20), fill="black")
    d.line((6, 104, W - 7, 104), fill="black", width=3)
    d.text((24, 116), "SHIP TO", font=font(18, True), fill="black")
    y = 142
    for line in (p["name"], p["street"], f"{p['city']} {p['pincode']}", "India"):
        d.text((24, y), line, font=font(28, True), fill="black")
        y += 38
    d.line((6, 310, W - 7, 310), fill="black", width=3)
    d.text((24, 322), "FROM  Northwind Home Store, Whitefield, Bengaluru 560066", font=font(16), fill="black")
    d.text((24, 352), f"Order {p['order_id']}", font=font(20), fill="black")
    d.text((360, 352), f"Weight {p['label_kg']:.2f} kg", font=font(20, True), fill="black")
    d.line((6, 390, W - 7, 390), fill="black", width=3)
    x = 40  # a barcode-looking pattern; not a scannable code
    r2 = random.Random(p["awb"])
    while x < W - 50:
        w = r2.choice((2, 3, 5))
        d.rectangle((x, 412, x + w, 560), fill="black")
        x += w + r2.choice((2, 3, 4))
    d.text((W // 2, 578), p["awb"], font=font(36, mono=True), fill="black", anchor="ma")
    d.line((6, 636, W - 7, 636), fill="black", width=3)
    mx = 24
    for m in p["marks"]:
        if m == "lithium_battery":
            d.rectangle((mx, 656, mx + 190, 830), outline=(200, 20, 20), width=8)
            d.text((mx + 95, 676), "LITHIUM", font=font(24, True), fill="black", anchor="ma")
            d.text((mx + 95, 708), "BATTERY", font=font(24, True), fill="black", anchor="ma")
            d.rectangle((mx + 50, 748, mx + 140, 790), outline="black", width=4)
            d.text((mx + 95, 798), "UN3481", font=font(18, True), fill="black", anchor="ma")
            mx += 210
        if m == "fragile":
            d.rectangle((mx, 656, mx + 190, 830), outline="black", width=4)
            d.text((mx + 95, 726), "FRAGILE", font=font(28, True), fill=(200, 20, 20), anchor="ma")
            mx += 210

    # place the label on a cardboard box, at a slight angle, in warehouse light
    photo = Image.new("RGB", (1000, 1150), (176 + rnd.randint(-8, 8), 136, 92))
    pd = ImageDraw.Draw(photo)
    for _ in range(40):
        yy = rnd.randint(0, 1150)
        pd.line((0, yy, 1000, yy + rnd.randint(-30, 30)), fill=(160, 120, 80), width=1)
    pd.rectangle((0, 520 + rnd.randint(-20, 20), 1000, 580), fill=(205, 190, 150))  # packing tape
    rot = lab.rotate(rnd.uniform(-4, 4), expand=True, fillcolor=(176, 136, 92))
    photo.paste(rot, (180 + rnd.randint(-30, 30), 120 + rnd.randint(-20, 20)))
    if p.get("smudge"):
        sm = Image.new("L", photo.size, 0)
        ImageDraw.Draw(sm).ellipse((300, 470, 820, 760), fill=255)
        photo = Image.composite(photo.filter(ImageFilter.GaussianBlur(9)), photo, sm.filter(ImageFilter.GaussianBlur(25)))
    return photo


def main():
    out = ROOT / "samples" / "photos"
    out.mkdir(parents=True, exist_ok=True)
    P = [  # what the WMS knows about each parcel
        dict(parcel_id="PCL-701", order_id="ORD-7701", name="Anika Rao", street="14 Lake View Road", city="Bengaluru",
             pincode="560034", serial="40215538", contents="steel kettle", lithium=False, fragile=False, scale_kg=1.62),
        dict(parcel_id="PCL-702", order_id="ORD-7702", name="Kabir Shah", street="7 Marine Lines", city="Mumbai",
             pincode="400020", serial="40215539", contents="laptop backpack", lithium=False, fragile=False, scale_kg=1.21),
        dict(parcel_id="PCL-703", order_id="ORD-7703", name="Meera Iyer", street="22 Anna Salai", city="Chennai",
             pincode="600002", serial="40215540", contents="ANC headphones (lithium battery)", lithium=True,
             fragile=False, scale_kg=0.68),
        dict(parcel_id="PCL-704", order_id="ORD-7704", name="Rohan Gupta", street="5 Park Street", city="Kolkata",
             pincode="700016", serial="40215541", contents="ceramic dinner set", lithium=False, fragile=True,
             scale_kg=3.40),
        dict(parcel_id="PCL-705", order_id="ORD-7705", name="Sara Thomas", street="31 Banjara Hills Road 2",
             city="Hyderabad", pincode="500034", serial="40215542", contents="cotton bedsheet", lithium=False,
             fragile=False, scale_kg=0.92),
        dict(parcel_id="PCL-706", order_id="ORD-7706", name="Dev Malhotra", street="9 Koregaon Park Lane 3",
             city="Pune", pincode="411001", serial="40215543", contents="cast iron pan", lithium=False, fragile=False,
             scale_kg=2.85),
        dict(parcel_id="PCL-707", order_id="ORD-7707", name="Ira Bhat", street="2 Mall Road", city="Shimla",
             pincode="171001", serial="40215544", contents="wool scarf", lithium=False, fragile=False, scale_kg=0.31),
        dict(parcel_id="PCL-708", order_id="ORD-7708", name="Nikhil Menon", street="18 Residency Road",
             city="Bengaluru", pincode="560025", serial="40215545", contents="yoga mat", lithium=False, fragile=False,
             scale_kg=1.05),
    ]
    for p in P:
        p["awb"] = awb(p["serial"])
    by = {p["parcel_id"]: p for p in P}

    def lab_for(pid, **over):
        src = dict(by[pid])
        src.update(label_kg=src["scale_kg"],
                   marks=(["lithium_battery"] if src["lithium"] else []) + (["fragile"] if src["fragile"] else []))
        src.update(over)
        return src

    labels = {
        "PCL-701": lab_for("PCL-701"),
        "PCL-702": lab_for("PCL-702", awb="SX" + by["PCL-702"]["serial"] + str((s10_check_digit(by["PCL-702"]["serial"]) + 3) % 10) + "IN"),
        "PCL-703": lab_for("PCL-703", marks=[]),            # lithium in the box, no battery mark on the label
        "PCL-704": lab_for("PCL-705"),                      # labels of 704 and 705 swapped at packing
        "PCL-705": lab_for("PCL-704"),
        "PCL-706": lab_for("PCL-706", label_kg=1.00),       # label says 1 kg, the scale says 2.85 kg
        "PCL-707": lab_for("PCL-707"),                      # carrier doesn't serve this pincode
        "PCL-708": lab_for("PCL-708", smudge=True),         # label wet or smudged in transit to the dock
    }
    for i, (pid, lp) in enumerate(labels.items()):
        label(lp, 10 + i).save(out / f"{pid}.jpg", quality=88)

    with open(ROOT / "samples" / "manifest.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["parcel_id", "order_id", "awb", "ship_to_name", "city", "pincode", "contents", "contains_lithium",
                    "fragile", "scale_kg", "photo"])
        for p in P:
            w.writerow([p["parcel_id"], p["order_id"], p["awb"], p["name"], p["city"], p["pincode"], p["contents"],
                        p["lithium"], p["fragile"], p["scale_kg"], f"{p['parcel_id']}.jpg"])
    print("wrote", len(P), "label photos and samples/manifest.csv")


if __name__ == "__main__":
    main()
