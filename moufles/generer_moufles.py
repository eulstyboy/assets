import math, random, sys
from PIL import Image, ImageDraw, ImageOps, ImageFont

OUT = sys.argv[1]
SS = 3                      # suréchantillonnage pour des bords lisses
W, H = 680, 780             # taille finale d'une moufle (px @300 dpi)
CW, CH = W*SS, H*SS
OUTLINE = (30, 30, 30)
T = int(0.024*CW)           # épaisseur du contour

def body_shapes(d, grow=0, fill=255):
    g = grow
    x0, x1, y0 = 0.30*CW-g, 0.92*CW+g, 0.03*CH-g
    d.ellipse([x0, y0, x1, y0+(x1-x0)], fill=fill)
    d.rectangle([x0, y0+(x1-x0)/2, x1, 0.86*CH+g], fill=fill)

def thumb_layer(grow=0):
    lay = Image.new("L", (CW, CH), 0)
    d = ImageDraw.Draw(lay)
    cx, cy = 0.25*CW, 0.50*CH
    rx, ry = 0.125*CW+grow, 0.20*CH+grow
    d.ellipse([cx-rx, cy-ry, cx+rx, cy+ry], fill=255)
    return lay.rotate(32, center=(cx, cy+0.10*CH), resample=Image.BICUBIC)

def cuff_box(grow=0):
    return [0.27*CW-grow, 0.77*CH-grow, 0.95*CW+grow, 0.975*CH+grow]

def mitten_mask(grow=0):
    m = thumb_layer(grow)
    body_shapes(ImageDraw.Draw(m), grow)
    return m

# ---------- motifs ----------
def p_dots(d, bg, fg):
    d.rectangle([0, 0, CW, CH], fill=bg)
    s, r = 0.20*CW, 0.055*CW
    for j, y in enumerate(frange(-s, CH+s, s*0.87)):
        off = s/2 if j % 2 else 0
        for x in frange(-s+off, CW+s, s):
            d.ellipse([x-r, y-r, x+r, y+r], fill=fg)

def p_hstripes(d, bg, fg):
    d.rectangle([0, 0, CW, CH], fill=bg)
    b = 0.085*CW
    for y in frange(0, CH, 2*b):
        d.rectangle([0, y, CW, y+b], fill=fg)

def p_vstripes(d, bg, fg):
    d.rectangle([0, 0, CW, CH], fill=bg)
    b = 0.075*CW
    for x in frange(0, CW, 2*b):
        d.rectangle([x, 0, x+b, CH], fill=fg)

def star(cx, cy, R, r=None, n=5, rot=-90):
    r = r or R*0.45
    pts = []
    for i in range(2*n):
        a = math.radians(rot + i*180/n)
        rr = R if i % 2 == 0 else r
        pts.append((cx+rr*math.cos(a), cy+rr*math.sin(a)))
    return pts

def p_stars(d, bg, fg):
    d.rectangle([0, 0, CW, CH], fill=bg)
    s, R = 0.25*CW, 0.085*CW
    for j, y in enumerate(frange(-s, CH+s, s*0.85)):
        off = s/2 if j % 2 else 0
        for x in frange(-s+off, CW+s, s):
            d.polygon(star(x, y, R), fill=fg)

def heart(cx, cy, size):
    pts = []
    for i in range(80):
        t = 2*math.pi*i/80
        x = 16*math.sin(t)**3
        y = 13*math.cos(t)-5*math.cos(2*t)-2*math.cos(3*t)-math.cos(4*t)
        pts.append((cx+x*size/16, cy-y*size/16))
    return pts

def p_hearts(d, bg, fg):
    d.rectangle([0, 0, CW, CH], fill=bg)
    s, sz = 0.25*CW, 0.085*CW
    for j, y in enumerate(frange(-s, CH+s, s*0.85)):
        off = s/2 if j % 2 else 0
        for x in frange(-s+off, CW+s, s):
            d.polygon(heart(x, y, sz), fill=fg)

def p_checker(d, bg, fg):
    d.rectangle([0, 0, CW, CH], fill=bg)
    c = 0.16*CW
    for j, y in enumerate(frange(0, CH, c)):
        for i, x in enumerate(frange(0, CW, c)):
            if (i+j) % 2 == 0:
                d.rectangle([x, y, x+c, y+c], fill=fg)

def p_zigzag(d, bg, fg):
    d.rectangle([0, 0, CW, CH], fill=bg)
    per, amp, w = 0.20*CW, 0.06*CW, int(0.045*CW)
    for y0 in frange(0, CH+per, 0.21*CW):
        pts = []
        for k, x in enumerate(frange(-per, CW+per, per/2)):
            pts.append((x, y0 + (amp if k % 2 else -amp)))
        d.line(pts, fill=fg, width=w, joint="curve")

def p_snow(d, bg, fg):
    d.rectangle([0, 0, CW, CH], fill=bg)
    s, R, w = 0.26*CW, 0.075*CW, int(0.018*CW)
    for j, y in enumerate(frange(-s, CH+s, s*0.85)):
        off = s/2 if j % 2 else 0
        for x in frange(-s+off, CW+s, s):
            for a in (90, 30, 150):
                ca, sa = math.cos(math.radians(a)), math.sin(math.radians(a))
                d.line([(x-R*ca, y-R*sa), (x+R*ca, y+R*sa)], fill=fg, width=w)
            d.ellipse([x-w, y-w, x+w, y+w], fill=fg)

def p_triangles(d, bg, fg):
    d.rectangle([0, 0, CW, CH], fill=bg)
    s, h = 0.22*CW, 0.15*CW
    for j, y in enumerate(frange(-s, CH+s, s)):
        off = s/2 if j % 2 else 0
        for x in frange(-s+off, CW+s, s):
            d.polygon([(x, y-h/2), (x-h*0.6, y+h/2), (x+h*0.6, y+h/2)], fill=fg)

def p_flowers(d, bg, fg, center=(255, 214, 0)):
    d.rectangle([0, 0, CW, CH], fill=bg)
    s, pr = 0.27*CW, 0.04*CW
    for j, y in enumerate(frange(-s, CH+s, s*0.85)):
        off = s/2 if j % 2 else 0
        for x in frange(-s+off, CW+s, s):
            for k in range(5):
                a = math.radians(-90 + k*72)
                px, py = x+1.25*pr*math.cos(a), y+1.25*pr*math.sin(a)
                d.ellipse([px-pr, py-pr, px+pr, py+pr], fill=fg)
            d.ellipse([x-pr*0.8, y-pr*0.8, x+pr*0.8, y+pr*0.8], fill=center)

def p_diag(d, bg, fg):
    d.rectangle([0, 0, CW, CH], fill=bg)
    b = 0.075*CW*math.sqrt(2)
    for c in frange(-CH, CW+CH, 2*b):
        d.polygon([(c, 0), (c+b, 0), (c+b-CH, CH), (c-CH, CH)], fill=fg)

def p_rainbow(d, bg, fg):
    cols = [(229, 57, 53), (251, 140, 0), (255, 214, 0), (67, 160, 71), (30, 99, 214), (123, 31, 162)]
    b = 0.10*CW
    for i, y in enumerate(frange(0, CH, b)):
        d.rectangle([0, y, CW, y+b], fill=cols[i % len(cols)])

def frange(a, b, s):
    x = a
    while x < b:
        yield x
        x += s

WHITE = (255, 255, 255)
PAIRS = [  # motif, fond, motif-couleur, poignet
    (p_dots,      (229, 57, 53),  WHITE,           WHITE),
    (p_hstripes,  (30, 99, 214),  (255, 214, 0),   (255, 214, 0)),
    (p_vstripes,  (46, 158, 68),  WHITE,           (27, 110, 45)),
    (p_stars,     (26, 35, 126),  (255, 214, 0),   (255, 214, 0)),
    (p_hearts,    (248, 187, 208), (216, 27, 96),  (216, 27, 96)),
    (p_checker,   (123, 31, 162), WHITE,           (123, 31, 162)),
    (p_zigzag,    (251, 140, 0),  WHITE,           (190, 90, 0)),
    (p_snow,      (0, 172, 193),  WHITE,           WHITE),
    (p_triangles, (255, 214, 0),  (33, 33, 33),    (33, 33, 33)),
    (p_flowers,   (156, 204, 101), (236, 64, 122), (236, 64, 122)),
    (p_diag,      (121, 85, 72),  (255, 224, 178), (255, 224, 178)),
    (p_rainbow,   WHITE,          WHITE,           WHITE),
]

def shade(c, f):
    return tuple(max(0, int(v*f)) for v in c)

def make_mitten(pat, bg, fg, cuff):
    img = Image.new("RGB", (CW, CH), WHITE)
    d = ImageDraw.Draw(img)
    # contour (formes agrandies, en noir)
    img.paste(OUTLINE, (0, 0), mitten_mask(T))
    d.rounded_rectangle(cuff_box(T), radius=0.05*CW+T, fill=OUTLINE)
    # motif dans la main + pouce
    patt = Image.new("RGB", (CW, CH), bg)
    pat(ImageDraw.Draw(patt), bg, fg)
    img.paste(patt, (0, 0), mitten_mask(0))
    # poignet côtelé (contour redessiné par-dessus la main)
    d.rounded_rectangle(cuff_box(T), radius=0.05*CW+T, fill=OUTLINE)
    box = cuff_box(0)
    d.rounded_rectangle(box, radius=0.05*CW, fill=cuff)
    rib = shade(cuff, 0.82) if cuff != WHITE else (200, 200, 200)
    for x in frange(box[0]+0.06*CW, box[2]-0.03*CW, 0.07*CW):
        d.line([(x, box[1]+0.03*CH), (x, box[3]-0.03*CH)], fill=rib, width=int(0.012*CW))
    return img.resize((W, H), Image.LANCZOS)

# Page A4 portrait 300 dpi
PW, PH = 2480, 3508
COLS, ROWS = 3, 4
TOP, BOTTOM = 150, 170
cw, ch = PW // COLS, (PH - TOP - BOTTOM) // ROWS

rights = [make_mitten(*p) for p in PAIRS]
lefts = [ImageOps.mirror(m) for m in rights]

order2 = list(range(len(PAIRS)))
rnd = random.Random(7)
while True:
    rnd.shuffle(order2)
    if all(order2[i] != i for i in range(len(order2))):
        break

try:
    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 40)
except Exception:
    font = ImageFont.load_default()

for pageno, (mittens, order) in enumerate([(lefts, list(range(12))), (rights, order2)], 1):
    page = Image.new("RGB", (PW, PH), WHITE)
    for k, idx in enumerate(order):
        r, c = divmod(k, COLS)
        x = c*cw + (cw - W)//2
        y = TOP + r*ch + (ch - H)//2
        page.paste(mittens[idx], (x, y))
    ImageDraw.Draw(page).text((PW//2, PH-80), f"{pageno}/2", fill=(170, 170, 170), font=font, anchor="mm")
    page.save(f"{OUT}/moufles_page{pageno}.jpg", quality=95, dpi=(300, 300))
print("ok", order2)
