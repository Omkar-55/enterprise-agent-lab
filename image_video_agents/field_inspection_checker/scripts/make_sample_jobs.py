"""Generate synthetic field jobs (meter replacements) with photos carrying EXIF time and GPS,
including realistic gaps and red flags. Sites, serials and readings are fictional.

    python scripts/make_sample_jobs.py
"""
from __future__ import annotations

import csv
import json
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
PH = ROOT / "samples" / "photos"
W, H = 1200, 900


def font(size, bold=True, mono=False):
    name = "DejaVuSansMono-Bold.ttf" if mono else f"DejaVuSans{'-Bold' if bold else ''}.ttf"
    p = Path("/usr/share/fonts/truetype/dejavu") / name
    return ImageFont.truetype(str(p), size) if p.exists() else ImageFont.load_default()


def backdrop(seed):
    rnd = random.Random(seed)
    img = Image.new("RGB", (W, H), tuple(rnd.randint(150, 200) for _ in range(3)))
    d = ImageDraw.Draw(img)
    for _ in range(40):  # wall texture
        x, y = rnd.randint(0, W), rnd.randint(0, H)
        d.rectangle((x, y, x + rnd.randint(20, 120), y + rnd.randint(4, 14)), fill=tuple(rnd.randint(130, 210) for _ in range(3)))
    return img, d


def meter_display(reading, seed):
    img, d = backdrop(seed)
    d.rounded_rectangle((250, 150, 950, 750), 30, fill=(225, 225, 220), outline=(90, 90, 90), width=6)
    d.rectangle((330, 260, 870, 420), fill=(20, 40, 30))
    d.text((360, 290), f"{reading:07.1f}", font=font(96, mono=True), fill=(120, 255, 140))
    d.text((760, 430), "kWh", font=font(40), fill=(40, 40, 40))
    d.text((330, 520), "OLD METER", font=font(30, False), fill=(60, 60, 60))
    return img


def serial_plate(serial, seed):
    img, d = backdrop(seed)
    d.rounded_rectangle((200, 280, 1000, 620), 20, fill=(185, 190, 195), outline=(70, 70, 70), width=5)
    d.text((240, 320), "SINGLE PHASE STATIC METER", font=font(30), fill=(30, 30, 30))
    d.text((240, 400), f"SN {serial}", font=font(64, mono=True), fill=(10, 10, 10))
    d.text((240, 520), "230V  10-60A  50Hz  Class 1", font=font(28, False), fill=(40, 40, 40))
    return img


def seal(seed):
    img, d = backdrop(seed)
    d.rectangle((300, 200, 900, 700), fill=(210, 210, 205), outline=(80, 80, 80), width=6)
    d.rectangle((380, 520, 820, 640), fill=(60, 60, 60))  # terminal cover
    d.line([(600, 520), (600, 420)], fill=(30, 30, 30), width=6)
    d.rounded_rectangle((560, 330, 640, 430), 12, fill=(220, 30, 30))  # seal tag
    d.text((568, 365), "S-77", font=font(22), fill="white")
    return img


def site(site_id, seed):
    img, d = backdrop(seed)
    d.rectangle((0, 650, W, H), fill=(110, 100, 90))
    d.rectangle((420, 180, 820, 700), fill=(120, 140, 120), outline=(50, 60, 50), width=6)  # cabinet
    d.rectangle((480, 260, 760, 520), fill=(225, 225, 220))
    d.rectangle((120, 120, 380, 260), fill=(255, 255, 255), outline=(20, 20, 20), width=4)
    d.text((140, 150), "SITE", font=font(30), fill=(20, 20, 20))
    d.text((140, 195), site_id, font=font(40, mono=True), fill=(200, 20, 20))
    return img


def dms(v):
    deg = int(v)
    m = int((v - deg) * 60)
    s = round(((v - deg) * 60 - m) * 60, 2)
    return (float(deg), float(m), s)


def save(img, name, taken, lat, lon, blur=0):
    if blur:
        img = img.filter(ImageFilter.GaussianBlur(blur))
    e = Image.Exif()
    e[0x0110] = "FieldPhone 5"
    e[0x8769] = {0x9003: taken}
    e[0x8825] = {1: "N", 2: dms(lat), 3: "E", 4: dms(lon)}
    img.save(PH / name, "JPEG", quality=87, exif=e)


SITES = {"BLR-0412": (12.9716, 77.5946), "BLR-0518": (12.9352, 77.6245), "BLR-0633": (13.0358, 77.5970),
         "BLR-0701": (12.9081, 77.6476), "BLR-0815": (12.9592, 77.6974)}


def main():
    PH.mkdir(parents=True, exist_ok=True)
    jobs = []

    def job(jid, site_id, done, reported, serial, shots):
        jobs.append({"job_id": jid, "site_id": site_id, "job_type": "meter_replacement", "technician": f"TECH-{jid[-2:]}",
                     "completed_at": done, "reported_final_reading": reported, "new_meter_serial": serial,
                     "site_lat": SITES[site_id][0], "site_lon": SITES[site_id][1],
                     "photos": ";".join(shots)})

    lat, lon = SITES["BLR-0412"]
    save(meter_display(4821.6, 1), "JOB-201_old_meter.jpg", "2026:12:22 10:05:10", lat, lon)
    save(serial_plate("MTR48213K", 2), "JOB-201_serial.jpg", "2026:12:22 10:21:44", lat, lon)
    save(seal(3), "JOB-201_seal.jpg", "2026:12:22 10:24:02", lat, lon)
    save(site("BLR-0412", 4), "JOB-201_site.jpg", "2026:12:22 10:26:30", lat, lon)
    job("JOB-201", "BLR-0412", "2026-12-22T10:40:00", 4821.6, "MTR48213K",
        ["JOB-201_old_meter.jpg", "JOB-201_serial.jpg", "JOB-201_seal.jpg", "JOB-201_site.jpg"])

    lat, lon = SITES["BLR-0518"]  # seal photo missing
    save(meter_display(10392.4, 5), "JOB-202_old_meter.jpg", "2026:12:22 12:10:00", lat, lon)
    save(serial_plate("MTR51102A", 6), "JOB-202_serial.jpg", "2026:12:22 12:30:12", lat, lon)
    save(site("BLR-0518", 7), "JOB-202_site.jpg", "2026:12:22 12:33:40", lat, lon)
    job("JOB-202", "BLR-0518", "2026-12-22T12:45:00", 10392.4, "MTR51102A",
        ["JOB-202_old_meter.jpg", "JOB-202_serial.jpg", "JOB-202_site.jpg"])

    lat, lon = SITES["BLR-0633"]  # digits transposed in the job sheet; serial photo blurred
    save(meter_display(7315.2, 8), "JOB-203_old_meter.jpg", "2026:12:23 09:02:00", lat, lon)
    save(serial_plate("MTR60077C", 9), "JOB-203_serial.jpg", "2026:12:23 09:20:00", lat, lon, blur=7)
    save(seal(10), "JOB-203_seal.jpg", "2026:12:23 09:22:00", lat, lon)
    save(site("BLR-0633", 11), "JOB-203_site.jpg", "2026:12:23 09:25:00", lat, lon)
    job("JOB-203", "BLR-0633", "2026-12-23T09:40:00", 7351.2, "MTR60077C",
        ["JOB-203_old_meter.jpg", "JOB-203_serial.jpg", "JOB-203_seal.jpg", "JOB-203_site.jpg"])

    # Photos taken far from the site and a day before the job was closed.
    away = (13.1986, 77.7066)
    save(meter_display(2210.9, 12), "JOB-204_old_meter.jpg", "2026:12:22 18:05:00", *away)
    save(serial_plate("MTR70031B", 13), "JOB-204_serial.jpg", "2026:12:22 18:10:00", *away)
    save(seal(14), "JOB-204_seal.jpg", "2026:12:22 18:12:00", *away)
    save(site("BLR-0701", 15), "JOB-204_site.jpg", "2026:12:22 18:14:00", *away)
    job("JOB-204", "BLR-0701", "2026-12-23T16:30:00", 2210.9, "MTR70031B",
        ["JOB-204_old_meter.jpg", "JOB-204_serial.jpg", "JOB-204_seal.jpg", "JOB-204_site.jpg"])

    # Serial plate photo reused from JOB-201; sheet says another serial.
    lat, lon = SITES["BLR-0815"]
    save(meter_display(658.0, 16), "JOB-205_old_meter.jpg", "2026:12:23 14:00:00", lat, lon)
    reused = Image.open(PH / "JOB-201_serial.jpg").resize((1100, 825))
    save(reused, "JOB-205_serial.jpg", "2026:12:23 14:15:00", lat, lon)
    save(seal(17), "JOB-205_seal.jpg", "2026:12:23 14:18:00", lat, lon)
    save(site("BLR-0815", 18), "JOB-205_site.jpg", "2026:12:23 14:20:00", lat, lon)
    job("JOB-205", "BLR-0815", "2026-12-23T14:35:00", 658.0, "MTR81554D",
        ["JOB-205_old_meter.jpg", "JOB-205_serial.jpg", "JOB-205_seal.jpg", "JOB-205_site.jpg"])

    with (ROOT / "samples" / "jobs.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(jobs[0].keys()))
        w.writeheader()
        w.writerows(jobs)
    print(f"wrote {len(jobs)} jobs and {len(list(PH.glob('*.jpg')))} photos")


if __name__ == "__main__":
    main()
