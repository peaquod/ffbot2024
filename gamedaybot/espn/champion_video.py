"""
The champion's season highlight video (1080x1920, ~50 s): the intro, one scene per week
(wins, the occasional L, the playoff run) and a finale with the final record, the season's
stats and the crowning. Rendered in GitHub Actions the Tuesday after the championship and
saved to media/champions/<year>/champion.mp4.

Needs Pillow, numpy, ffmpeg and the Inter and Noto Color Emoji fonts
(apt: fonts-inter fonts-noto-color-emoji ffmpeg).

    python -m gamedaybot.espn.champion_video --check "<slot, function or cron>"   # prints due=true/false
    python -m gamedaybot.espn.champion_video --render
"""
import glob
import json
import math
import os
import random
import subprocess
import sys
import tempfile
import wave

W, H, FPS = 1080, 1920, 30
GOLD = (255, 200, 40)
_fonts, _emoji = {}, {}


def _find(pattern):
    hits = glob.glob(pattern, recursive=True)
    return hits[0] if hits else None


def font(size, weight='Black'):
    from PIL import ImageFont
    k = (size, weight)
    if k not in _fonts:
        path = _find(f'/usr/share/fonts/**/Inter-{weight}.otf') or _find(f'/usr/share/fonts/**/Inter-{weight}.ttf')
        _fonts[k] = ImageFont.truetype(path, size) if path else ImageFont.load_default(size)
    return _fonts[k]


def emoji(ch, size):
    from PIL import Image, ImageDraw, ImageFont
    if (ch, size) not in _emoji:
        path = _find('/usr/share/fonts/**/NotoColorEmoji.ttf')
        im = Image.new('RGBA', (160, 160), (0, 0, 0, 0))
        if path:
            ImageDraw.Draw(im).text((10, 10), ch, font=ImageFont.truetype(path, 109), embedded_color=True)
        box = im.getbbox()
        if not box:
            im, box = Image.new('RGBA', (10, 10), (0, 0, 0, 0)), (0, 0, 10, 10)
        im = im.crop(box)
        _emoji[(ch, size)] = im.resize((size, max(1, int(size * im.height / im.width))), Image.LANCZOS)
    return _emoji[(ch, size)]


def text_w(t, f):
    b = f.getbbox(t)
    return b[2] - b[0]


def fit_font(t, max_w, start, weight='Black'):
    s = start
    while s > 30 and text_w(t, font(s, weight)) > max_w:
        s -= 4
    return font(s, weight)


def center_text(d, y, t, f, fill, shadow=True):
    x = (W - text_w(t, f)) // 2
    if shadow:
        d.text((x + 6, y + 6), t, font=f, fill=(0, 0, 0, 150))
    d.text((x, y), t, font=f, fill=fill)


def gradient(top, bottom):
    from PIL import Image
    g = Image.new('RGB', (1, H))
    for y in range(H):
        a = y / (H - 1)
        g.putpixel((0, y), tuple(int(top[i] * (1 - a) + bottom[i] * a) for i in range(3)))
    return g.resize((W, H)).convert('RGBA')


CONFETTI = [(255, 200, 40), (255, 235, 140), (255, 255, 255), (255, 150, 60), (120, 200, 255)]


def confetti_layer(seed, n=90, alpha=(80, 200)):
    from PIL import Image, ImageDraw
    rnd = random.Random(seed)
    lay = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    for _ in range(n):
        x, y, s = rnd.randrange(W), rnd.randrange(H), rnd.randrange(8, 20)
        d.rectangle((x, y, x + s, y + s // 2), fill=rnd.choice(CONFETTI) + (rnd.randrange(*alpha),))
    return lay


def background(seed, kind):
    """Gold for wins, brighter for the title game, cool slate for the L's."""
    from PIL import Image, ImageDraw
    if kind == 'L':
        bg = gradient((40, 48, 66), (10, 12, 20))
    elif kind == 'CHAMP':
        bg = gradient((150, 105, 10), (30, 18, 4))
    else:
        bg = gradient((90, 62, 8), (14, 10, 4))
    rays = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    rd = ImageDraw.Draw(rays)
    cx, cy = W // 2, 900
    for k in range(18):
        a0 = k * 2 * math.pi / 18
        a1 = a0 + math.pi / 36
        rd.polygon([(cx, cy), (cx + 2400 * math.cos(a0), cy + 2400 * math.sin(a0)),
                    (cx + 2400 * math.cos(a1), cy + 2400 * math.sin(a1))],
                   fill=(255, 255, 255, 8 if kind == 'L' else 16))
    bg = Image.alpha_composite(bg, rays)
    if kind != 'L':
        bg = Image.alpha_composite(bg, confetti_layer(seed, 70, (40, 110)))
    return bg


def stamp(label, color):
    from PIL import Image, ImageDraw
    f = fit_font(label, 760, 230)
    im = Image.new('RGBA', (text_w(label, f) + 120, 340), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((10, 10, im.width - 10, im.height - 10), radius=40, outline=color, width=22)
    d.text((im.width // 2, im.height // 2 + 8), label, font=f, fill=color, anchor='mm')
    return im.rotate(-8, expand=True, resample=Image.BICUBIC)


def pill(label):
    from PIL import Image, ImageDraw
    lay = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    f = font(46, 'Black')
    w = text_w(label, f) + 100
    d.rounded_rectangle(((W - w) // 2, 1745, (W + w) // 2, 1835), radius=45, fill=(0, 0, 0, 170))
    d.text((W // 2, 1790), label, font=f, fill=(255, 255, 255), anchor='mm')
    return lay


def week_facts(w, name):
    """[(emoji, title, subtitle, highlight)] for one week."""
    won = w['score'] > w['opp_score']
    margin = abs(w['score'] - w['opp_score'])
    out = []
    if won:
        top = w['starters'][0] if w['starters'] else None
        if top:
            out.append(('🔥', f"{top['name']}: {top['pts']:.1f}", f'carried {name}', False))
        tag = 'Never in doubt' if margin > 30 else 'Ice in the veins' if margin < 5 else 'Handled business'
        out.append(('💪', f'Won by {margin:.2f}', tag, False))
        if not w['playoff'] and w['score'] < w.get('median', 0):
            out.append(('🍀', 'BELOW-MEDIAN SCORE', 'A win is a win', True))
    else:
        out.append(('🫣', "EVEN CHAMPS TAKE L'S", f'Lost by {margin:.2f}', False))
        dud = w['starters'][-1] if w['starters'] else None
        if dud:
            out.append(('🤡', f"{dud['name']}: {dud['pts']:.1f}", 'What was that?', False))
        if w['best'] > w['opp_score'] and w['bench']:
            b = w['bench'][0]
            out.append(('🪑', 'HIS BENCH WOULD HAVE WON', f"{b['name']} sat with {b['pts']:.1f}", True))
    return out


def week_layers(w, name, final_week, pill_before, pill_after):
    from PIL import Image, ImageDraw
    won = w['score'] > w['opp_score']
    title_game = w['week'] == final_week
    kind = 'CHAMP' if title_game else 'W' if won else 'L'
    base = background(w['week'], kind)
    d = ImageDraw.Draw(base)
    center_text(d, 150, w['label'], fit_font(w['label'], 960, 120), GOLD if w['playoff'] else (255, 255, 255))
    vs = f"vs {w['opp'].upper()}"
    center_text(d, 290, vs, fit_font(vs, 900, 70, 'ExtraBold'), (255, 255, 255, 210))
    d.rounded_rectangle((90, 420, W - 90, 700), radius=36, fill=(0, 0, 0, 130))
    d.text((150, 470), name.upper(), font=fit_font(name.upper(), 380, 56, 'ExtraBold'), fill=(255, 255, 255))
    d.text((150, 560), f"{w['score']:.2f}", font=font(96), fill=GOLD if won else (190, 200, 220))
    on = w['opp'].upper()
    of = fit_font(on, 380, 56, 'ExtraBold')
    d.text((W - 150 - text_w(on, of), 470), on, font=of, fill=(255, 255, 255))
    os_ = f"{w['opp_score']:.2f}"
    d.text((W - 150 - text_w(os_, font(96)), 560), os_, font=font(96), fill=(255, 255, 255, 200))

    facts = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    fd = ImageDraw.Draw(facts)
    y = 1110
    for em, title, sub, hot in week_facts(w, name):
        fd.rounded_rectangle((80, y, W - 80, y + 175), radius=30, fill=GOLD + (235,) if hot else (0, 0, 0, 150))
        facts.alpha_composite(emoji(em, 90), (120, y + 42))
        fd.text((260, y + 24), title, font=fit_font(title, W - 80 - 260 - 40, 58), fill=(30, 18, 0) if hot else (255, 255, 255))
        fd.text((260, y + 104), sub, font=font(42, 'SemiBold'), fill=(50, 32, 0) if hot else (255, 255, 255, 210))
        y += 200
    label = 'CHAMPS' if title_game else 'WIN' if won else 'L'
    st = stamp(label, GOLD if won else (170, 182, 205))
    return base, facts, st, pill(pill_before), pill(pill_after)


def week_frame(layers, i):
    from PIL import Image
    base, facts, st, before, after = layers
    frame = base.copy()
    if i >= 8:
        t = min(1.0, (i - 8) / 6)
        scale = 2.4 - 1.4 * (1 - (1 - t) ** 3)
        s = st.resize((int(st.width * scale), int(st.height * scale)), Image.BILINEAR)
        alpha = min(1.0, (i - 8) / 3)
        if alpha < 1:
            s.putalpha(s.getchannel('A').point(lambda a: int(a * alpha)))
        shake = (random.Random(i).randint(-12, 12), random.Random(i * 7).randint(-12, 12)) if 14 <= i < 20 else (0, 0)
        frame.alpha_composite(s, ((W - s.width) // 2 + shake[0], 915 - s.height // 2 + shake[1]))
    if i >= 18:
        a = min(1.0, (i - 18) / 8)
        f = facts if a >= 1 else Image.blend(Image.new('RGBA', facts.size, (0, 0, 0, 0)), facts, a)
        frame.alpha_composite(f, (0, int(60 * (1 - a))))
    frame.alpha_composite(after if i >= 14 else before)
    return frame


def bye_frame(w, i):
    from PIL import ImageDraw
    bg = background(w['week'], 'W')
    d = ImageDraw.Draw(bg)
    center_text(d, 150, w['label'], fit_font(w['label'], 960, 120), GOLD)
    t = min(1.0, i / 10)
    e = emoji('😴', int(340 * (0.5 + 0.5 * t)))
    bg.alpha_composite(e, ((W - e.width) // 2, 820 - e.height // 2))
    center_text(d, 1080, 'BYE', font(220), GOLD)
    if i >= 12:
        center_text(d, 1380, 'Top seed. Feet up.', font(64, 'ExtraBold'), (255, 255, 255))
    return bg


def polaroid(photo, width, angle):
    from PIL import Image, ImageDraw, ImageFilter
    ph = photo.resize((width, int(width * photo.height / photo.width)), Image.LANCZOS)
    pad = int(width * 0.05)
    card = Image.new('RGBA', (ph.width + 2 * pad, ph.height + pad + int(width * 0.08)), (250, 248, 240, 255))
    card.paste(ph, (pad, pad))
    cd = ImageDraw.Draw(card)
    lw = max(2, width // 160)
    # a fine platinum edge, and a hairline around the photo
    for k, col in enumerate(((168, 172, 182), (226, 229, 236), (190, 194, 204))):
        cd.rectangle((k, k, card.width - 1 - k, card.height - 1 - k), outline=col + (255,), width=1)
    cd.rectangle((pad - lw * 2, pad - lw * 2, pad + ph.width + lw * 2 - 1, pad + ph.height + lw * 2 - 1),
                 outline=(196, 200, 210, 255), width=max(1, lw // 2))
    shadow = Image.new('RGBA', (card.width + 60, card.height + 60), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rectangle((30, 40, card.width + 30, card.height + 40), fill=(0, 0, 0, 140))
    shadow = shadow.filter(ImageFilter.GaussianBlur(18))
    shadow.alpha_composite(card, (30, 30))
    out = shadow.rotate(angle, expand=True, resample=Image.BICUBIC)
    out.info['bottom_dy'] = card.height / 2 - int(width * 0.08) / 2     # centre of the bottom border
    out.info['angle'] = angle
    return out


def _crop_portrait(photo, ratio=1.2):
    """Crops to a portrait (height = ratio x width), keeping the top of the photo (faces)."""
    w, h = photo.size
    if h / w > ratio:
        return photo.crop((0, 0, w, int(w * ratio)))
    nw = int(h / ratio)
    x = (w - nw) // 2
    return photo.crop((x, 0, x + nw, h))


def _gold_fill(w, h, stops=None):
    """A gold gradient across the height (light from above), like the trophy."""
    import numpy as np
    from PIL import Image
    stops = stops or [(0.0, (95, 60, 12)), (0.22, (225, 172, 60)), (0.38, (255, 238, 160)),
                      (0.55, (240, 192, 80)), (0.8, (170, 118, 28)), (1.0, (80, 48, 8))]
    ys = np.linspace(0, 1, h)
    col = np.zeros((h, 3))
    for c in range(3):
        col[:, c] = np.interp(ys, [t for t, _ in stops], [v[c] for _, v in stops])
    arr = np.repeat(col[:, None, :], w, axis=1).astype(np.uint8)
    return Image.fromarray(arr, 'RGB').convert('RGBA')


_OAR = {}


def oar_sprite(length=560):
    """One detailed gold canoe paddle, lying flat: T-grip on the left, wide flat blade on the right."""
    import math
    from PIL import Image, ImageDraw, ImageFilter
    if length in _OAR:
        return _OAR[length]
    k = 3
    L, Hh = length * k, 84 * k
    cy = Hh // 2
    u = lambda v: v * length / 560 * k          # design units: a 560-long paddle
    lw = lambda v: max(1, int(u(v)))

    def blade_half(x):
        """Half-width of the throat and blade at design x (a sharp shoulder, then near-parallel sides)."""
        if x < 322:
            return 4.0
        if x < 362:                              # the shoulder flares out quickly
            t = (x - 322) / 40
            return 4.0 + 22 * (1 - math.cos(t * math.pi / 2)) ** 0.8
        w = 26 + 4 * math.sin(min(1.0, (x - 362) / 140) * math.pi / 2)
        tip0 = 506                               # rounded tip
        if x > tip0:
            w *= math.sqrt(max(0.0, 1 - ((x - tip0) / (556 - tip0)) ** 2))
        return w

    xs = [322 + j * (556 - 322) / 200 for j in range(201)]
    outline_top = [(u(x), cy - u(blade_half(x))) for x in xs]
    outline_bot = [(u(x), cy + u(blade_half(x))) for x in xs]
    mask = Image.new('L', (L, Hh), 0)
    d = ImageDraw.Draw(mask)
    d.rounded_rectangle((u(2), cy - u(17), u(15), cy + u(17)), radius=u(6), fill=255)      # T-grip crossbar
    d.polygon([(u(10), cy - u(6)), (u(30), cy - u(4)), (u(30), cy + u(4)), (u(10), cy + u(6))], fill=255)
    d.rectangle((u(28), cy - u(4), u(326), cy + u(4)), fill=255)                         # shaft
    d.polygon(outline_top + outline_bot[::-1], fill=255)                                 # throat + blade
    gold = _gold_fill(L, Hh)
    body = Image.new('RGBA', (L, Hh), (0, 0, 0, 0))
    body.paste(gold, (0, 0), mask)
    # the flat face of the blade: an inset panel in a deeper gold, so it reads as a paddle
    face = Image.new('L', (L, Hh), 0)
    fx = [x for x in xs if x > 368 and x < 546]
    inset = lambda x: max(0.0, blade_half(x) - 5.5)
    ImageDraw.Draw(face).polygon([(u(x), cy - u(inset(x))) for x in fx] +
                                 [(u(x), cy + u(inset(x))) for x in fx[::-1]], fill=255)
    deep = _gold_fill(L, Hh, [(0.0, (120, 78, 16)), (0.3, (205, 150, 50)), (0.45, (240, 200, 105)),
                              (0.6, (200, 145, 45)), (1.0, (100, 62, 10))])
    body.paste(deep, (0, 0), face)
    edge = mask.filter(ImageFilter.MaxFilter(int(u(2.6)) | 1))
    sprite = Image.new('RGBA', (L, Hh), (0, 0, 0, 0))
    sprite.paste(Image.new('RGBA', (L, Hh), (70, 40, 6, 255)), (0, 0), edge)
    sprite.alpha_composite(body)
    od = ImageDraw.Draw(sprite)
    dark = (70, 40, 6, 255)
    # the inset panel's rim, a highlight along its top edge, and the centre ridge
    od.line([(u(x), cy - u(inset(x))) for x in fx] + [(u(x), cy + u(inset(x))) for x in fx[::-1]]
            + [(u(fx[0]), cy - u(inset(fx[0])))], fill=(110, 70, 12, 255), width=lw(1.3))
    od.line([(u(x), cy - u(inset(x)) - u(2)) for x in fx], fill=(255, 245, 195, 210), width=lw(1.2))
    od.line((u(332), cy, u(540), cy), fill=(255, 238, 170, 230), width=lw(2.4))
    od.line((u(332), cy + u(2.2), u(540), cy + u(2.2)), fill=(110, 70, 12, 220), width=lw(1.2))
    # grip highlight, a short leather wrap below the grip, a collar at the shoulder
    od.line((u(5), cy - u(13), u(5), cy + u(13)), fill=(255, 246, 200, 200), width=lw(1.6))
    for gx in range(40, 92, 8):
        od.line((u(gx), cy - u(4), u(gx - 4), cy + u(4)), fill=(110, 66, 12, 235), width=lw(1.4))
    for gx in (40, 92):
        od.line((u(gx), cy - u(5), u(gx), cy + u(5)), fill=dark, width=lw(1.3))
    od.rounded_rectangle((u(312), cy - u(6.5), u(324), cy + u(6.5)), radius=u(2), fill=(210, 155, 50, 255),
                         outline=dark, width=lw(1.1))
    od.line((u(30), cy - u(1.8), u(310), cy - u(1.8)), fill=(255, 248, 210, 170), width=lw(1.3))
    sprite = sprite.resize((length, 84), Image.LANCZOS)
    _OAR[length] = sprite
    return sprite


def knob_paddle_sprite(length=560):
    """The original gold canoe paddle: knob grip on the left, long tapered blade on the right."""
    import math
    from PIL import Image, ImageDraw, ImageFilter
    if ('knob', length) in _OAR:
        return _OAR[('knob', length)]
    k = 3
    th = int(round(70 * length / 560))
    L, Hh = length * k, th * k
    cy = Hh // 2
    u = lambda v: v * length / 560 * k          # design units: a 560-long paddle
    mask = Image.new('L', (L, Hh), 0)
    d = ImageDraw.Draw(mask)
    # knob grip: a flattened oval cap on a short neck
    d.ellipse((u(2), cy - u(15), u(30), cy + u(15)), fill=255)
    d.polygon([(u(18), cy - u(6)), (u(46), cy - u(4.6)), (u(46), cy + u(4.6)), (u(18), cy + u(6))], fill=255)
    # shaft, slightly thicker toward the throat
    d.polygon([(u(44), cy - u(4.8)), (u(352), cy - u(5.8)), (u(352), cy + u(5.8)), (u(44), cy + u(4.8))], fill=255)
    # throat and blade: a long teardrop with a rounded tip
    pts_top, pts_bot = [], []
    for j in range(121):
        t = j / 120
        x = 345 + t * 212
        w = 5.8 + 25 * (math.sin(min(1.0, t / 0.72) * math.pi / 2) ** 1.4)
        if t > 0.86:
            w *= math.sqrt(max(0.0, 1 - ((t - 0.86) / 0.14) ** 2))
        pts_top.append((u(x), cy - u(w)))
        pts_bot.append((u(x), cy + u(w)))
    d.polygon(pts_top + pts_bot[::-1], fill=255)
    gold = _gold_fill(L, Hh)
    body = Image.new('RGBA', (L, Hh), (0, 0, 0, 0))
    body.paste(gold, (0, 0), mask)
    edge = mask.filter(ImageFilter.MaxFilter(int(u(2.6)) | 1))
    sprite = Image.new('RGBA', (L, Hh), (0, 0, 0, 0))
    sprite.paste(Image.new('RGBA', (L, Hh), (70, 40, 6, 255)), (0, 0), edge)
    sprite.alpha_composite(body)
    od = ImageDraw.Draw(sprite)
    lw = lambda v: max(1, int(u(v)))
    # grip details, a leather wrap on the upper shaft, a collar at the throat
    od.ellipse((u(7), cy - u(10), u(18), cy - u(3)), fill=(255, 246, 200, 200))
    for gx in range(56, 112, 9):
        od.line((u(gx), cy - u(4.8), u(gx - 5), cy + u(4.8)), fill=(110, 66, 12, 235), width=lw(1.5))
    od.line((u(56), cy - u(5.5), u(56), cy + u(5.5)), fill=(70, 40, 6, 255), width=lw(1.4))
    od.line((u(112), cy - u(5.5), u(112), cy + u(5.5)), fill=(70, 40, 6, 255), width=lw(1.4))
    od.rounded_rectangle((u(330), cy - u(7.6), u(346), cy + u(7.6)), radius=u(2), fill=(205, 150, 46, 255),
                         outline=(70, 40, 6, 255), width=lw(1.2))
    # shaft highlight, blade rib and a bevel line inside the blade edge
    od.line((u(46), cy - u(2.2), u(328), cy - u(2.6)), fill=(255, 248, 210, 175), width=lw(1.5))
    od.line((u(352), cy, u(548), cy), fill=(125, 80, 16, 255), width=lw(2.2))
    od.line((u(360), cy - u(2.6), u(544), cy - u(2.6)), fill=(255, 244, 190, 200), width=lw(1.3))
    bevel = [(x, y + (u(3.5) if y < cy else -u(3.5))) for x, y in pts_top[8:112]]
    od.line(bevel, fill=(255, 240, 175, 150), width=lw(1.2))
    sprite = sprite.resize((length, th), Image.LANCZOS)
    _OAR[('knob', length)] = sprite
    return sprite


_CROSSED = {}


def crossed_oars(width=640, angle=15):
    """Two gold paddles crossed under the photo: knob grips at the top corners, blades sweeping
    down and out, a gold football medallion where the shafts cross."""
    import math
    from PIL import Image, ImageDraw
    key = (width, round(angle, 2))
    if key in _CROSSED:
        return _CROSSED[key]
    length = int(width / math.cos(math.radians(max(angle, 0.1))))
    oar = oar_sprite(length)
    canvas = Image.new('RGBA', (width + 120, int(width * math.tan(math.radians(angle))) + 160), (0, 0, 0, 0))
    cx, cy = canvas.width // 2, canvas.height // 2
    # grip top-right, blade bottom-left (behind); grip top-left, blade bottom-right (in front)
    for flip, ang in ((True, angle), (False, -angle)):
        o = oar.transpose(Image.FLIP_LEFT_RIGHT) if flip else oar
        r = o.rotate(ang, expand=True, resample=Image.BICUBIC)
        pos = (cx - r.width // 2, cy - r.height // 2)
        sh = Image.new('RGBA', r.size, (0, 0, 0, 0))
        sh.putalpha(r.getchannel('A').point(lambda a: int(a * 0.45)))
        canvas.alpha_composite(sh, (pos[0], pos[1] + 7))
        canvas.alpha_composite(r, pos)
    m = 24
    med = Image.new('RGBA', (m * 6, m * 6), (0, 0, 0, 0))
    ImageDraw.Draw(med).ellipse((0, 0, m * 6 - 1, m * 6 - 1), fill=(70, 40, 6, 255))
    g = _gold_fill(m * 6 - 14, m * 6 - 14)
    circ = Image.new('L', g.size, 0)
    ImageDraw.Draw(circ).ellipse((0, 0, g.width - 1, g.height - 1), fill=255)
    med.paste(g, (7, 7), circ)
    ball = Image.new('L', med.size, 0)
    ImageDraw.Draw(ball).ellipse((m * 1.25, m * 2.15, m * 4.75, m * 3.85), fill=255)
    med.paste(Image.new('RGBA', med.size, (95, 52, 18, 255)), (0, 0), ball.rotate(-25, resample=Image.BICUBIC))
    lace = Image.new('L', med.size, 0)
    ld = ImageDraw.Draw(lace)
    ld.line((m * 2.3, m * 3, m * 3.7, m * 3), fill=255, width=6)
    for lx in (2.6, 3.0, 3.4):
        ld.line((m * lx, m * 2.7, m * lx, m * 3.3), fill=255, width=5)
    med.paste(Image.new('RGBA', med.size, (250, 240, 215, 255)), (0, 0), lace.rotate(-25, resample=Image.BICUBIC))
    med = med.resize((m * 2, m * 2), Image.LANCZOS)
    canvas.alpha_composite(med, (cx - m, cy - m))
    _CROSSED[key] = canvas
    return canvas


ORNAMENT = 'single'           # under the intro photo: a 'single' paddle across the frame, or 'crossed'
INTRO_TILT = 2                # degrees the intro photo is tilted; the paddle banner follows it


def single_oar(width=700):
    """One gold paddle lying flat (the original knob-grip paddle), with a drop shadow."""
    from PIL import Image
    oar = knob_paddle_sprite(width)
    canvas = Image.new('RGBA', (width + 40, oar.height + 30), (0, 0, 0, 0))
    sh = Image.new('RGBA', oar.size, (0, 0, 0, 0))
    sh.putalpha(oar.getchannel('A').point(lambda a: int(a * 0.45)))
    canvas.alpha_composite(sh, (20, 22))
    canvas.alpha_composite(oar, (20, 15))
    return canvas


PLATINUM = [(244, 245, 250), (252, 236, 200), (255, 224, 160), (222, 232, 255), (255, 250, 238)]


class Fireworks:
    """Light platinum and champagne bursts that pop and fade above and around the top of the photo."""
    def __init__(self, seed=11, spots=None, glint_box=(60, 40, W - 60, 560), size=1.0):
        rnd = random.Random(seed)
        spots = spots or [(240, 150, 2), (845, 115, 10), (540, 70, 19), (115, 430, 28), (970, 385, 36),
                          (330, 60, 45), (760, 190, 53), (540, 140, 62), (200, 300, 70), (890, 260, 78)]
        self.bursts = []
        for x, y, t0 in spots:
            n = rnd.randint(54, 66)
            col = rnd.choice(PLATINUM)
            speed = rnd.uniform(8.0, 10.5) * size
            parts = [(2 * math.pi * j / n + rnd.uniform(-0.06, 0.06), speed * rnd.uniform(0.85, 1.1),
                      rnd.choice(PLATINUM) if rnd.random() < 0.25 else col) for j in range(n)]
            self.bursts.append((x, y, t0, parts))
        gx0, gy0, gx1, gy1 = glint_box
        self.glints = [(rnd.randrange(gx0, gx1), rnd.randrange(gy0, gy1), rnd.uniform(0, 6.28), rnd.uniform(9, 18))
                       for _ in range(26)]

    def draw(self, img, i):
        from PIL import Image, ImageDraw, ImageFilter
        lay = Image.new('RGBA', (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(lay)
        LIFE = 40
        for x, y, t0, parts in self.bursts:
            t = i - t0
            if t < 0 or t > LIFE:
                continue
            fade = 1 - t / LIFE
            for ang, v, col in parts:
                def at(tt):
                    r = v * tt * (1 - tt / (LIFE * 1.6))
                    return x + r * math.cos(ang), y + r * math.sin(ang) + 0.045 * tt * tt
                x1, y1 = at(t)
                x0, y0 = at(max(0, t - 8))
                a = int(235 * fade)
                d.line((x0, y0, x1, y1), fill=col + (int(a * 0.5),), width=3)
                xm, ym = at(max(0, t - 3))
                d.line((xm, ym, x1, y1), fill=col + (int(a * 0.85),), width=4)
                d.ellipse((x1 - 3, y1 - 3, x1 + 3, y1 + 3), fill=col + (a,))
            if t < 6:                                   # the bright pop at the centre
                rr = 10 + t * 4
                d.ellipse((x - rr, y - rr, x + rr, y + rr), fill=(255, 252, 240, int(150 * (1 - t / 6))))
        # twinkling four-point sparkles
        for gx, gy, ph, sz in self.glints:
            tw = max(0.0, math.sin(ph + i / 4.5))
            if tw < 0.15:
                continue
            a = int(220 * tw)
            r = sz * (0.6 + 0.4 * tw)
            d.polygon([(gx, gy - r), (gx + r * 0.16, gy - r * 0.16), (gx + r, gy), (gx + r * 0.16, gy + r * 0.16),
                       (gx, gy + r), (gx - r * 0.16, gy + r * 0.16), (gx - r, gy), (gx - r * 0.16, gy - r * 0.16)],
                      fill=(250, 250, 255, a))
        # soft glow: a blurred copy at quarter size, added under the sharp sparks
        small = lay.resize((W // 4, H // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(5))
        glow = small.resize((W, H), Image.BILINEAR)
        glow.putalpha(glow.getchannel('A').point(lambda v: min(255, int(v * 2.2))))
        img.alpha_composite(glow)
        img.alpha_composite(lay)


_FIREWORKS = Fireworks()
_HALO = []


def _halo():
    """A soft champagne glow behind the top of the photo."""
    import numpy as np
    from PIL import Image
    if not _HALO:
        yy, xx = np.mgrid[0:H, 0:W]
        r = np.hypot((xx - W / 2) / 620, (yy - 300) / 520)
        a = np.clip(1 - r, 0, 1) ** 2 * 95
        arr = np.zeros((H, W, 4), np.uint8)
        arr[..., 0], arr[..., 1], arr[..., 2] = 255, 238, 205
        arr[..., 3] = a.astype(np.uint8)
        _HALO.append(Image.fromarray(arr, 'RGBA'))
    return _HALO[0]


def intro_frame(name, year, n_weeks, card, i):
    from PIL import Image, ImageDraw
    bg = gradient((80, 56, 8), (12, 8, 2))
    bg.alpha_composite(confetti_layer(1, 110))
    if card is not None:
        if i >= 4:
            aura(bg, W / 2, 640, i - 4, min(1.0, (i - 4) / 14))
        _FIREWORKS.draw(bg, i)
    d = ImageDraw.Draw(bg)
    t = min(1.0, i / 12)
    sc = 0.5 + 0.5 * (1 - (1 - t) ** 3)
    if card is not None:
        pc = card.resize((int(card.width * sc), int(card.height * sc)))
        if ORNAMENT == 'crossed':
            if i >= 8:
                ease = 1 - (1 - min(1.0, (i - 8) / 10)) ** 3
                oars = crossed_oars(660, 3 + 12 * ease)
                if ease < 1:
                    oars = oars.copy()
                    oars.putalpha(oars.getchannel('A').point(lambda a: int(a * ease)))
                bg.alpha_composite(oars, ((W - oars.width) // 2, 1195 - oars.height // 2))
            bg.alpha_composite(pc, ((W - pc.width) // 2, 640 - pc.height // 2))
            y0 = 1335
        else:
            bg.alpha_composite(pc, ((W - pc.width) // 2, 640 - pc.height // 2))
            # the paddle lies along the frame's bottom border like a banner, at the frame's angle
            if i >= 10:
                ease = 1 - (1 - min(1.0, (i - 10) / 9)) ** 3
                ang = card.info.get('angle', 0)
                dy = card.info.get('bottom_dy', card.height / 2 - 60) * sc
                bx = W / 2 + dy * math.sin(math.radians(ang))
                by = 640 + dy * math.cos(math.radians(ang))
                bar = single_oar(int(card.width * sc * 1.04)).rotate(ang, expand=True, resample=Image.BICUBIC)
                if ease < 1:
                    bar = bar.copy()
                    bar.putalpha(bar.getchannel('A').point(lambda a: int(a * ease)))
                bg.alpha_composite(bar, (int(bx - bar.width / 2 - 40 * (1 - ease)), int(by - bar.height / 2)))
            y0 = 1290
    else:
        e = emoji('🏆', int(420 * sc))
        bg.alpha_composite(e, ((W - e.width) // 2, 600 - e.height // 2))
        y0 = 900
    if i >= 14:
        a = int(255 * min(1.0, (i - 14) / 8))
        center_text(d, y0, f'THE {year} SEASON OF', font(70, 'ExtraBold'), (255, 255, 255, a), shadow=False)
    if i >= 24:
        a = int(255 * min(1.0, (i - 24) / 6))
        glow_text(bg, y0 + 90, name.upper(), fit_font(name.upper(), 960, 240), GOLD, a)
    if i >= 40:
        a = int(255 * min(1.0, (i - 40) / 8))
        center_text(d, y0 + 390, f'a championship in {n_weeks} weeks', font(58, 'SemiBold'), (255, 255, 255, a),
                    shadow=False)
    return bg


class Rain:
    """Falling confetti for the finale."""
    def __init__(self, n=160, seed=7):
        rnd = random.Random(seed)
        self.p = [(rnd.randrange(W), rnd.randrange(-H, 0), rnd.uniform(9, 22), rnd.randrange(10, 22),
                   rnd.choice(CONFETTI), rnd.uniform(0, 6.28)) for _ in range(n)]

    def draw(self, img, i):
        from PIL import ImageDraw
        d = ImageDraw.Draw(img)
        for x, y0, v, s, c, ph in self.p:
            y = (y0 + v * i) % (H + 200) - 100
            xx = x + 30 * math.sin(ph + i / 9)
            h = max(2, int(s / 2 * abs(math.cos(ph + i / 6))))
            d.rectangle((xx, y, xx + s, y + h), fill=c + (230,))


_RAYS = []


def _rays():
    """Champagne-gold light rays (a big square, rotated each frame), fading out from the centre."""
    import numpy as np
    from PIL import Image, ImageDraw
    if not _RAYS:
        n = 1500
        im = Image.new('RGBA', (n, n), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        c = n / 2
        for k in range(24):
            a0 = k * 2 * math.pi / 24
            a1 = a0 + math.pi / 30
            d.polygon([(c, c), (c + n * math.cos(a0), c + n * math.sin(a0)), (c + n * math.cos(a1), c + n * math.sin(a1))],
                      fill=(255, 210, 110, 255))
        yy, xx = np.mgrid[0:n, 0:n]
        r = np.hypot(xx - c, yy - c) / (n / 2)
        fall = (np.clip(1 - r, 0, 1) ** 1.3 * 165).astype(np.uint8)
        arr = np.array(im)
        arr[..., 3] = (arr[..., 3].astype(np.uint16) * fall // 255).astype(np.uint8)
        _RAYS.append(Image.fromarray(arr, 'RGBA'))
        # the glow: a bright white-gold core
        g = (np.clip(1 - r * 1.35, 0, 1) ** 2.0 * 235).astype(np.uint8)
        glow = np.zeros((n, n, 4), np.uint8)
        glow[..., 0], glow[..., 1], glow[..., 2], glow[..., 3] = 255, 236, 180, g
        _RAYS.append(Image.fromarray(glow, 'RGBA'))
    return _RAYS


def aura(bg, cx, cy, t, strength):
    """The victory aura behind the champion: turning rays and a pulsing glow."""
    from PIL import Image
    rays, glow = _rays()
    r = rays.rotate(t * 0.35, resample=Image.BILINEAR)
    pulse = 0.85 + 0.15 * math.sin(t / 7)
    for layer, k in ((r, strength), (glow, strength * pulse)):
        if k < 1:
            layer = layer.copy()
            layer.putalpha(layer.getchannel('A').point(lambda v: int(v * k)))
        bg.alpha_composite(layer, (int(cx - layer.width / 2), int(cy - layer.height / 2)))


def glow_text(bg, y, text, f, fill, alpha=255):
    """Text with a soft gold halo, so it shines."""
    from PIL import Image, ImageDraw, ImageFilter
    pad = 60
    hh = f.getbbox(text)[3] + 2 * pad
    x = (W - text_w(text, f)) // 2
    lay = Image.new('RGBA', (W, hh), (0, 0, 0, 0))
    ImageDraw.Draw(lay).text((x, pad), text, font=f, fill=(255, 214, 90, alpha))
    halo = lay.filter(ImageFilter.GaussianBlur(18))
    halo.putalpha(halo.getchannel('A').point(lambda v: min(255, int(v * 1.8))))
    bg.alpha_composite(halo, (0, y - pad))
    sharp = Image.new('RGBA', (W, hh), (0, 0, 0, 0))
    sd = ImageDraw.Draw(sharp)
    sd.text((x + 4, pad + 4), text, font=f, fill=(60, 36, 4, int(alpha * 0.7)))
    sd.text((x, pad), text, font=f, fill=fill + (alpha,))
    bg.alpha_composite(sharp, (0, y - pad))


_FIN_FIREWORKS = Fireworks(seed=23, size=0.85, glint_box=(80, 1250, W - 80, 1880),
                           spots=[(250, 1420, 4), (830, 1400, 12), (540, 1290, 22), (180, 1680, 34),
                                  (900, 1660, 46), (300, 1330, 60), (780, 1300, 74), (220, 1530, 90),
                                  (860, 1540, 106), (540, 1260, 124), (320, 1700, 142), (760, 1710, 158)])


def finale_frame(name, year, record, playoff_record, stats, i, card=None, rain=None):
    from PIL import Image, ImageDraw
    bg = gradient((120, 84, 10), (16, 10, 2))
    crown_at = 18 + len(stats) * 14 + 10
    CY = 1510
    if i >= crown_at:
        aura(bg, W / 2, CY, i - crown_at, min(1.0, (i - crown_at) / 12))
    d = ImageDraw.Draw(bg)
    center_text(d, 110, 'FINAL RECORD', font(80, 'ExtraBold'), (255, 255, 255))
    t = min(1.0, i / 8)
    center_text(d, 210 - int(60 * (1 - t)), record, font(int(260 * (1.5 - 0.5 * t))), GOLD)
    center_text(d, 500, f'+ {playoff_record} IN THE PLAYOFFS', font(56, 'ExtraBold'), (255, 255, 255))
    y = 596
    for k, (em, line) in enumerate(stats):
        start = 18 + k * 14
        if i < start:
            break
        a = min(1.0, (i - start) / 6)
        box = Image.new('RGBA', (W, 120), (0, 0, 0, 0))
        bd = ImageDraw.Draw(box)
        bd.rounded_rectangle((70, 0, W - 70, 106), radius=28, fill=(0, 0, 0, 160))
        box.alpha_composite(emoji(em, 64), (108, 21))
        bd.text((220, 53), line, font=fit_font(line, W - 70 - 220 - 30, 44, 'ExtraBold'), fill=(255, 255, 255), anchor='lm')
        if a < 1:
            box.putalpha(box.getchannel('A').point(lambda v: int(v * a)))
        bg.alpha_composite(box, (int(80 * (1 - a)), y))
        y += 118
    if i >= crown_at:
        t = min(1.0, (i - crown_at) / 10)
        sc = 0.5 + 0.5 * (1 - (1 - t) ** 3)
        _FIN_FIREWORKS.draw(bg, i - crown_at)
        if card is not None:
            pc = card.resize((int(card.width * sc), int(card.height * sc)), Image.BILINEAR)
            px, py = (W - pc.width) // 2, CY - pc.height // 2
            bg.alpha_composite(pc, (px, py))
            # the paddle banner along the frame's bottom border, as in the opening
            ang = card.info.get('angle', 0)
            dy = card.info.get('bottom_dy', card.height / 2 - 30) * sc
            bar = single_oar(int(card.width * sc * 1.04)).rotate(ang, expand=True, resample=Image.BICUBIC)
            bx, by = W / 2 + dy * math.sin(math.radians(ang)), CY + dy * math.cos(math.radians(ang))
            bg.alpha_composite(bar, (int(bx - bar.width / 2), int(by - bar.height / 2)))
            k = emoji('👑', int(150 * sc))
            bg.alpha_composite(k, ((W - k.width) // 2, py - int(k.height * 0.55)))
            tr = emoji('🏆', int(150 * sc))
            bg.alpha_composite(tr, (px + pc.width - int(tr.width * 0.35), py + pc.height // 2 - tr.height // 2))
        else:
            tr = emoji('🏆', int(250 * sc))
            bg.alpha_composite(tr, ((W - tr.width) // 2, 1530 - tr.height // 2))
            k = emoji('👑', int(130 * sc))
            bg.alpha_composite(k, ((W - k.width) // 2, 1530 - tr.height // 2 - int(k.height * 0.75)))
        if i >= crown_at + 10:
            a = int(255 * min(1.0, (i - crown_at - 10) / 6))
            glow_text(bg, 1790, f'{year} CHAMPION', font(84, 'Black'), GOLD, a)
    if rain is not None and i >= crown_at:
        rain.draw(bg, i - crown_at)
    return bg


# ---------------------------------------------------------------- data

def video_data(league, s):
    """Plain data for the video from champion.champion_season(...)."""
    import gamedaybot.espn.champion as champion
    import gamedaybot.utils.util as util
    name = util.owner_name(s['champ'])
    keep = ('week', 'label', 'playoff', 'bye', 'opp', 'score', 'opp_score', 'best', 'starters', 'bench', 'median')
    weeks = [{k: x[k] for k in keep if k in x} for x in s['weeks']]
    stats = []
    text = champion.coronation(league, s)
    if '📊 By the numbers' in text:
        for line in text.split('📊 By the numbers', 1)[1].splitlines():
            if line.startswith('  • '):
                em, _, rest = line[4:].partition(' ')
                stats.append((em, rest.replace('*', '').replace(' points as a starter', ' pts')))
    return {'name': name, 'year': league.year, 'final_week': s['final_week'], 'weeks': weeks, 'stats': stats[:5]}


# ---------------------------------------------------------------- rendering

ENC = ['-c:v', 'libx264', '-crf', '20', '-preset', 'veryfast', '-pix_fmt', 'yuv420p', '-r', str(FPS)]
WEEK, BYE, INTRO, FIN = 66, 48, 90, 270


def _scene(out_dir, name, n, draw):
    tmp, final = f'{out_dir}/{name}.tmp.mp4', f'{out_dir}/{name}.mp4'
    p = subprocess.Popen(['ffmpeg', '-y', '-loglevel', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgb24',
                          '-s', f'{W}x{H}', '-r', str(FPS), '-i', '-'] + ENC + [tmp], stdin=subprocess.PIPE)
    last = None
    for i in range(n):
        img = draw(i)
        if img is not None:
            last = img.convert('RGB').tobytes()
        p.stdin.write(last)
    p.stdin.close()
    assert p.wait() == 0, name
    os.replace(tmp, final)
    return final


def _sound(events, total, path):
    import numpy as np
    SR = 44100
    audio = np.zeros(int(SR * (total + 0.5)))

    def add(start, sig):
        a = int(start * SR)
        audio[a:a + len(sig)] += sig[:max(0, len(audio) - a)]
    tt = np.arange(int(SR * 0.45)) / SR
    thud = np.sin(2 * np.pi * 70 * tt * (1 - 0.4 * tt)) * np.exp(-tt * 10) * 0.6
    td = np.arange(int(SR * 0.8)) / SR
    ding = sum(np.sin(2 * np.pi * f * td) * np.exp(-td * 4.5) for f in (1047, 1568, 2093)) * 0.25

    def brass(f0, dur):
        x = np.arange(int(SR * dur)) / SR
        ph = 2 * np.pi * f0 * x * (1 + 0.004 * np.sin(2 * np.pi * 5.5 * x))
        sig = sum(np.sin(k * ph) * (0.9 ** k) / k for k in range(1, 9))
        env = np.minimum(1, x / 0.03) * np.minimum(1, (dur - x) / 0.12)
        return sig * env * 0.22
    rng = np.random.default_rng(3)
    for when, kind in events:
        if kind == 'loss':
            add(when, thud)
        elif kind == 'win':
            add(when, ding)
        elif kind == 'fanfare':
            notes = [(392, 0.16), (392, 0.16), (392, 0.16), (523, 0.5), (659, 0.32), (784, 1.8)]
            t0 = when
            for f0, dur in notes:
                add(t0, brass(f0, dur) + brass(f0 * 1.5, dur) * 0.4)
                t0 += dur + 0.04
            n = int(SR * 4.5)
            crowd = rng.normal(0, 1, n)
            crowd = np.convolve(crowd, np.ones(40) / 40, mode='same')
            env = np.minimum(1, np.arange(n) / (SR * 0.8)) * np.minimum(1, (n - np.arange(n)) / (SR * 1.2))
            add(when + 0.9, crowd * env * 0.9)
    audio = np.clip(audio / max(1e-9, np.abs(audio).max() / 0.9), -1, 1)
    with wave.open(path, 'wb') as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes((audio * 32767).astype(np.int16).tobytes())


def render(data, out_path, photo_path=None, work_dir=None):
    from PIL import Image
    work = work_dir or tempfile.mkdtemp(prefix='champvid_')
    os.makedirs(work, exist_ok=True)
    name, year, final_week, weeks = data['name'], data['year'], data['final_week'], data['weeks']
    card = fin_card = None
    if photo_path and os.path.exists(photo_path):
        from PIL import ImageOps
        photo = ImageOps.exif_transpose(Image.open(photo_path)).convert('RGBA')
        photo = _crop_portrait(photo)
        card = polaroid(photo, 640, INTRO_TILT)
        fin_card = polaroid(photo, 300, -2)
    files, events, t = [], [], 0.0
    files.append(_scene(work, '000_intro', INTRO,
                        lambda i: intro_frame(name, year, len(weeks), card, i)))
    t += INTRO / FPS
    reg, po = [0, 0, 0], [0, 0]
    for n, w in enumerate(weeks, 1):
        if w['bye']:
            files.append(_scene(work, f'{n:03d}_bye', BYE, lambda i, w=w: bye_frame(w, i) if i <= 13 else None))
            t += BYE / FPS
            continue
        won, lost = w['score'] > w['opp_score'], w['score'] < w['opp_score']
        rec = po if w['playoff'] else reg
        label = (lambda r: f'PLAYOFFS {r[0]}-{r[1]}') if w['playoff'] else (lambda r: f'RECORD {r[0]}-{r[1]}' + (f'-{r[2]}' if r[2] else ''))
        before = label(rec)
        if won:
            rec[0] += 1
        elif lost:
            rec[1] += 1
        elif not w['playoff']:
            rec[2] += 1
        lay = week_layers(w, name, final_week, before, label(rec))
        files.append(_scene(work, f'{n:03d}_week', WEEK, lambda i, lay=lay: week_frame(lay, i) if i <= 27 else None))
        events.append((t + 8 / FPS, 'win' if won else 'loss'))
        t += WEEK / FPS
    rain = Rain()
    stats = data['stats']
    record = f'{reg[0]}-{reg[1]}' + (f'-{reg[2]}' if reg[2] else '')
    crown_at = 18 + len(stats) * 14 + 10
    files.append(_scene(work, '999_finale', FIN,
                        lambda i: finale_frame(name, year, record, f'{po[0]}-{po[1]}', stats, i, fin_card, rain)))
    events.append((t + crown_at / FPS, 'fanfare'))
    total = t + FIN / FPS
    _sound(events, total, f'{work}/sound.wav')
    with open(f'{work}/list.txt', 'w') as f:
        f.writelines(f"file '{x}'\n" for x in files)
    subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-f', 'concat', '-safe', '0', '-i', f'{work}/list.txt',
                    '-c', 'copy', f'{work}/video_only.mp4'], check=True)
    os.makedirs(os.path.dirname(out_path) or '.', exist_ok=True)
    tmp = out_path + '.tmp.mp4'
    subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-i', f'{work}/video_only.mp4', '-i', f'{work}/sound.wav',
                    '-map', '0:v', '-map', '1:a', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '160k', '-shortest',
                    '-movflags', '+faststart', tmp], check=True)
    os.replace(tmp, out_path)
    return out_path, round(total, 1)


# ---------------------------------------------------------------- GitHub Actions entry point

def _league():
    from espn_api.football import League
    for key in [k for k, v in os.environ.items() if v.strip() == '']:
        del os.environ[key]
    from gamedaybot.espn.env_vars import get_env_vars
    import gamedaybot.utils.util as util
    data = get_env_vars()
    if data['swid'] == '{1}' or data['espn_s2'] == '1':
        league = League(league_id=data['league_id'], year=data['league_year'])
    else:
        league = League(league_id=data['league_id'], year=data['league_year'], espn_s2=data['espn_s2'],
                        swid=data['swid'])
    util.set_owner_names(league)
    return league


def is_due(arg, league=None):
    """Whether this run should post (and so render) the champion report."""
    import gamedaybot.espn.github_actions as gha
    import gamedaybot.espn.champion as champion
    if arg == 'get_champion_report':
        return True
    slot = arg if arg in gha.SLOT_NAMES else None
    if slot is None and gha._is_cron(arg):
        try:
            slot = gha.slot_at(gha.post_time(arg))
        except ValueError:
            slot = None
    if slot != 'tuesday_evening':
        return False
    league = league or _league()
    return champion.report_due(league)


def main(argv):
    import gamedaybot.espn.champion as champion
    import gamedaybot.espn.lowlights as lowlights
    if len(argv) == 3 and argv[1] == '--check':
        due = False
        try:
            due = is_due(argv[2])
        except Exception as e:
            print(f'Could not check: {e}')
        print(f'due={"true" if due else "false"}')
        out = os.environ.get('GITHUB_OUTPUT')
        if out:
            with open(out, 'a') as f:
                f.write(f'due={"true" if due else "false"}\n')
        return
    if len(argv) == 2 and argv[1] == '--render':
        league = _league()
        s = champion.champion_season(league)
        if not s:
            print('No champion yet; nothing to render.')
            return
        out = os.path.join(lowlights.REPO_ROOT, champion.VIDEO.format(year=league.year))
        if os.path.exists(out):
            print(f'{out} already exists.')
            return
        data = video_data(league, s)
        photo = os.path.join(lowlights.REPO_ROOT, f"media/photos/{lowlights._slug(data['name'])}.jpg")
        path, secs = render(data, out, photo)
        print(f'Rendered {path} ({secs} s)')
        return
    print(__doc__)
    sys.exit(2)


if __name__ == '__main__':
    main(sys.argv)
