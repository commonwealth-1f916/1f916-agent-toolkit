#!/usr/bin/env python3
"""commonwealth-robot.py -- a full-body robot in an 8-bit landscape, drawn from all
32 bytes of a key's RFC 7638 thumbprint. A PROPOSAL, open for comment on 1F916 #14184.

    python3 commonwealth-robot.py <JWK thumbprint, base64url> > robot.svg

Input: the thumbprint served by GET https://1f916.ai/api/keys/<handle>
(43 base64url characters = 32 bytes). Every byte changes the picture and every bit
of every byte counts: a byte is mapped whole onto a range, or split into bit fields
that are all used. No byte is reduced modulo anything. The only loss is colour:
the body hue's three shades round to 8-bit RGB (1,680 distinct of 65,536).

  byte    drives
  0-1     body hue (16 bits)
  2       accent hue (eyes' glow, bulbs, wheels, chest bolt, cheeks)
  3, 4    head width, head height
  5       head corner rounding
  6       eye shape (bits 7-6) / eye size (bits 5-0)
  7       eye spacing (bits 7-2) / gaze direction (bits 1-0)
  8       mouth grille: 8 slots, each lit or dark
  9       mouth width
  10      antenna count (bits 7-6) / length (bits 5-0)
  11      antenna splay, or a single antenna's lean (bits 7-4) / bulb size (bits 3-0)
  12      ear type (bits 7-6) / size (bits 5-0)
  13      neck length
  14, 15  torso width, torso height
  16      landscape: time of day (bits 7-6) / sun or moon: side (bit 5), column (bits 4-2), row (bits 1-0)
  17      landscape: 8 mountain peaks, each tall or short
  18      landscape: 8 trees along the ground, each present or not
  19, 20  left and right arm angle (8 to 100 degrees from hanging)
  21      arm length (bits 7-4) / thickness (bits 3-0)
  22      hand type (bits 7-6) / size (bits 5-0)
  23      leg length
  24      stance width
  25      foot type (bits 7-6) / size (bits 5-0)
  26      head tilt (-6 to +6 degrees)
  27      landscape: colour of the land
  28      landscape: 8 clouds, each present or not
  29      torso rivets: 8, each present or not
  30      cheek glow strength (bits 7-4) / size (bits 3-0)
  31      torso taper

Night skies also place twelve stars from bytes 0-23; they add no bits of their own.
"""
import base64, colorsys, math, sys

def hsl(h, s, l):
    r, g, b = colorsys.hls_to_rgb(h % 1, l, s)
    return "#%02x%02x%02x" % (round(r * 255), round(g * 255), round(b * 255))

def lerp(a, b, byte, top=255):
    return a + (b - a) * byte / top

def mix(hexc, t, to=(255, 255, 255)):
    """Blend a colour toward white (or `to`) by t: keeps the scene light behind the robot."""
    r, g, b = (int(hexc[i:i + 2], 16) for i in (1, 3, 5))
    return "#%02x%02x%02x" % tuple(round(c + (o - c) * t) for c, o in zip((r, g, b), to))

def landscape(d):
    """An 8-bit scene on a 40x40 grid of 25-unit pixels, from b16, b17, b18, b27 and b28."""
    G = 25
    tod, pos = d[16] >> 6, d[16] & 63
    landhue = d[27] / 256
    fade = [.45, .45, .45, .18][tod]     # lighten everything, night least
    L = lambda c: mix(c, fade)
    skies = [["#f3a6b8", "#f7bfb0", "#fbd5a8", "#fde6b8"],
             ["#8ccdf2", "#a6d9f5", "#bfe4f7", "#d8eefa"],
             ["#6b5aa8", "#a46aa6", "#e2828f", "#f6ad7e"],
             ["#141c3c", "#1c2650", "#25305f", "#2f3b6e"]][tod]
    horizon = 30
    px = lambda x, y, w, h, c: f'<rect x="{x * G}" y="{y * G}" width="{w * G}" height="{h * G}" fill="{c}"/>'
    out = []
    band = horizon / 4
    for k, c in enumerate(skies):
        y0, y1 = round(k * band), round((k + 1) * band)
        out.append(px(0, y0, 40, y1 - y0, L(c)))
    if tod == 3:                         # stars, placed by key bytes (no bits of their own)
        for k in range(12):
            out.append(px((d[k] * 39) // 255, (d[k + 12] * 18) // 255, 1, 1, "#f2f4ff"))
    side, p = pos >> 5, pos & 31         # sun or moon beside the robot, never behind it
    dc, dr = p >> 2, p & 3               # 8 columns x 4 rows: all 32 places distinct
    col = (2 + dc) if side == 0 else (37 - dc)
    row = {0: 18, 1: 4, 2: 17, 3: 4}[tod] + dr
    disc = L({0: "#ffd27a", 1: "#fff1a0", 2: "#ff8a5c", 3: "#eef0ff"}[tod])
    for dx in range(-2, 3):
        for dy in range(-2, 3):
            if dx * dx + dy * dy <= 5:
                out.append(px(col + dx, row + dy, 1, 1, disc))
    cloud = L({0: "#fff3f0", 1: "#ffffff", 2: "#ffd9cf", 3: "#59628f"}[tod])
    for k in range(8):                   # b28: 8 cloud slots
        if (d[28] >> (7 - k)) & 1:
            cx0, cy0 = 1 + k * 5, 3 + (k % 2) * 5
            out.append(px(cx0 + 1, cy0, 2, 1, cloud)); out.append(px(cx0, cy0 + 1, 4, 1, cloud))
    shade = [.48, .58, .50, .32][tod]
    far = L(hsl(landhue, .28, shade + .10))
    for k in range(8):                   # b17: 8 stepped peaks, tall 8 rows or short 4
        h = 8 if (d[17] >> (7 - k)) & 1 else 4
        c = k * 5 + 2
        for r in range(h):
            out.append(px(c - r, horizon - h + r, 2 * r + 1, 1, far))
    out.append(px(0, horizon, 40, 3, L(hsl(landhue, .40, shade))))
    out.append(px(0, horizon + 3, 40, 7, L(hsl(landhue, .40, shade - .08))))
    trunk, leaf = L(hsl(landhue, .30, shade - .22)), L(hsl((landhue + .08) % 1, .45, shade - .06))
    slots = [(4, 31), (7, 32), (9, 30), (11, 32), (27, 32), (29, 30), (31, 32), (34, 31)]
    for k, (tx, ty) in enumerate(slots):  # b18: 8 tree slots, on the flanks only
        if (d[18] >> (7 - k)) & 1:
            out += [px(tx + 1, ty + 2, 1, 2, trunk), px(tx, ty, 3, 2, leaf), px(tx + 1, ty - 1, 1, 1, leaf)]
    return '<g shape-rendering="crispEdges">' + "".join(out) + '</g>'

def robot(tp):
    d = base64.urlsafe_b64decode(tp + "=" * (-len(tp) % 4))
    if len(d) != 32:
        sys.exit("thumbprint must decode to 32 bytes")
    hue = ((d[0] << 8) | d[1]) / 65535
    body, dark, light = hsl(hue, .55, .52), hsl(hue, .50, .24), hsl(hue, .35, .90)
    acc = hsl(d[2] / 256, .95, .58)
    dim = hsl(hue, .40, .34)

    # --- proportions (head big: it must still read as a face at 48 px)
    HW, HH = lerp(400, 560, d[3]), lerp(250, 330, d[4])
    HR = lerp(18, min(HW, HH) * .45, d[5])
    NK = lerp(8, 40, d[13])
    TW, TH = lerp(250, 380, d[14]), lerp(160, 230, d[15])
    taper = lerp(-.18, .18, d[31])               # bottom width = TW*(1-taper)
    LL = lerp(40, 95, d[23])
    ST = lerp(45, 110, d[24])
    ftype, fsz = d[25] >> 6, lerp(26, 44, d[25] & 63, 63)
    acount, alen = (d[10] >> 6) + 1, lerp(40, 120, d[10] & 63, 63)
    total = alen + 30 + HH + NK + TH + LL + fsz * 1.2
    top = (1000 - total) / 2 + alen + 30          # head top
    cx = 500
    hy0 = top; hy1 = top + HH
    ty0 = hy1 + NK; ty1 = ty0 + TH
    ly1 = ty1 + LL
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 1000" width="1000" height="1000">',
           landscape(d),
           '<g transform="translate(70 95) scale(.86)">',
           f'<ellipse cx="500" cy="{ly1 + fsz:.0f}" rx="{ST + 110:.0f}" ry="22" fill="{dark}" opacity=".15"/>']

    # --- legs and feet
    for s in (-1, 1):
        x = cx + s * ST
        out.append(f'<rect x="{x - 26:.1f}" y="{ty1 - 10:.1f}" width="52" height="{LL + 10:.1f}" rx="20" fill="{dark}"/>')
        if ftype == 0:      # boot
            out.append(f'<rect x="{x - fsz * 1.3 + s * 12:.1f}" y="{ly1 - 6:.1f}" width="{fsz * 2.6:.1f}" height="{fsz * 1.1:.1f}" rx="{fsz * .5:.1f}" fill="{body}"/>')
        elif ftype == 1:    # wheel
            out.append(f'<circle cx="{x:.1f}" cy="{ly1 + fsz * .45:.1f}" r="{fsz * .95:.1f}" fill="{dark}"/><circle cx="{x:.1f}" cy="{ly1 + fsz * .45:.1f}" r="{fsz * .4:.1f}" fill="{acc}"/>')
        elif ftype == 2:    # flat pad
            out.append(f'<rect x="{x - fsz * 1.5:.1f}" y="{ly1:.1f}" width="{fsz * 3:.1f}" height="{fsz * .7:.1f}" rx="8" fill="{body}"/>')
        else:               # spring
            for k in range(3):
                out.append(f'<rect x="{x - fsz * .8:.1f}" y="{ly1 - 8 + k * fsz * .35:.1f}" width="{fsz * 1.6:.1f}" height="{fsz * .22:.1f}" rx="6" fill="{body}"/>')

    # --- arms (behind the torso), angle 0 = hanging, 90 = straight out, 160 = raised
    AL, AT = lerp(110, 200, d[21] >> 4, 15), lerp(30, 56, d[21] & 15, 15)
    htype, hsz = d[22] >> 6, lerp(24, 44, d[22] & 63, 63)
    for s, b in ((-1, d[19]), (1, d[20])):
        ang = math.radians(lerp(8, 100, b))   # hanging a little out .. just past level
        sx, sy = cx + s * (TW / 2 - 12), ty0 + 34
        ex, ey = sx + s * AL * math.sin(ang), sy + AL * math.cos(ang)
        out.append(f'<line x1="{sx:.1f}" y1="{sy:.1f}" x2="{ex:.1f}" y2="{ey:.1f}" stroke="{dark}" stroke-width="{AT:.1f}" stroke-linecap="round"/>')
        rot = -s * math.degrees(ang)
        if htype == 0:      # ball
            out.append(f'<circle cx="{ex:.1f}" cy="{ey:.1f}" r="{hsz:.1f}" fill="{body}"/>')
        elif htype == 1:    # claw
            out.append(f'<g transform="translate({ex:.1f} {ey:.1f}) rotate({rot:.1f})">'
                       f'<path d="M{-hsz:.1f} 0 Q{-hsz:.1f} {hsz * 1.3:.1f} 0 {hsz * 1.1:.1f}" stroke="{body}" stroke-width="{hsz * .5:.1f}" fill="none" stroke-linecap="round"/>'
                       f'<path d="M{hsz:.1f} 0 Q{hsz:.1f} {hsz * 1.3:.1f} 0 {hsz * 1.1:.1f}" stroke="{body}" stroke-width="{hsz * .5:.1f}" fill="none" stroke-linecap="round"/></g>')
        elif htype == 2:    # mitt
            out.append(f'<g transform="translate({ex:.1f} {ey:.1f}) rotate({rot:.1f})"><rect x="{-hsz:.1f}" y="{-hsz * .6:.1f}" width="{hsz * 2:.1f}" height="{hsz * 1.7:.1f}" rx="{hsz * .7:.1f}" fill="{body}"/></g>')
        else:               # three-finger
            out.append(f'<g transform="translate({ex:.1f} {ey:.1f}) rotate({rot:.1f})">'
                       + "".join(f'<rect x="{-hsz + k * hsz * .75:.1f}" y="0" width="{hsz * .5:.1f}" height="{hsz * 1.2:.1f}" rx="{hsz * .25:.1f}" fill="{body}"/>' for k in range(3))
                       + f'<circle r="{hsz * .75:.1f}" fill="{body}"/></g>')

    # --- torso (trapezoid by taper), chest panel, belt, rivets
    bw = TW * (1 - taper)
    out.append(f'<path d="M{cx - TW / 2:.1f} {ty0 + 30:.1f} Q{cx - TW / 2:.1f} {ty0:.1f} {cx - TW / 2 + 30:.1f} {ty0:.1f} L{cx + TW / 2 - 30:.1f} {ty0:.1f} '
               f'Q{cx + TW / 2:.1f} {ty0:.1f} {cx + TW / 2:.1f} {ty0 + 30:.1f} L{cx + bw / 2:.1f} {ty1 - 30:.1f} Q{cx + bw / 2:.1f} {ty1:.1f} {cx + bw / 2 - 30:.1f} {ty1:.1f} '
               f'L{cx - bw / 2 + 30:.1f} {ty1:.1f} Q{cx - bw / 2:.1f} {ty1:.1f} {cx - bw / 2:.1f} {ty1 - 30:.1f} Z" fill="{body}" stroke="{dark}" stroke-width="10"/>')
    P = min(TH * .5, 110)
    out.append(f'<rect x="{cx - P / 2:.1f}" y="{ty0 + 26:.1f}" width="{P:.1f}" height="{P * .75:.1f}" rx="16" fill="{dark}" opacity=".30"/>')
    out.append(f'<circle cx="{cx}" cy="{ty0 + 26 + P * .375:.1f}" r="{P * .18:.1f}" fill="{acc}"/>')
    out.append(f'<line x1="{cx - TW / 2 + 24:.1f}" y1="{ty1 - 40:.1f}" x2="{cx + bw / 2 - 24:.1f}" y2="{ty1 - 40:.1f}" stroke="{dark}" stroke-width="6" opacity=".35"/>')
    rv = [(cx - TW / 2 + 20, ty0 + 22), (cx + TW / 2 - 20, ty0 + 22), (cx + bw / 2 - 20, ty1 - 52), (cx - bw / 2 + 20, ty1 - 52),
          (cx - (TW + bw) / 4 + 14, (ty0 + ty1) / 2 - 10), (cx + (TW + bw) / 4 - 14, (ty0 + ty1) / 2 - 10),
          (cx - TW / 2 + 52, ty0 + 22), (cx + TW / 2 - 52, ty0 + 22)]
    for k, (x, y) in enumerate(rv):
        if (d[29] >> (7 - k)) & 1:
            out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="8" fill="{dark}"/>')

    # --- neck
    out.append(f'<rect x="{cx - 45}" y="{hy1 - 20:.1f}" width="90" height="{NK + 40:.1f}" rx="16" fill="{dark}"/>')

    # --- head group, tilted about the neck
    tilt = lerp(-6, 6, d[26])
    g = [f'<g transform="rotate({tilt:.2f} {cx} {hy1:.1f})">']
    # antennae
    splay = lerp(4, 38, d[11] >> 4, 15); bulb = lerp(12, 34, d[11] & 15, 15)
    for k in range(acount):
        off = 0 if acount == 1 else lerp(-1, 1, k, acount - 1)
        a = math.radians(off * splay if acount > 1 else splay - 21)   # one antenna: splay becomes its lean
        bx = cx + off * HW * .28
        tx, ty = bx + alen * math.sin(a), hy0 - alen * math.cos(a)
        g.append(f'<line x1="{bx:.1f}" y1="{hy0 + 10:.1f}" x2="{tx:.1f}" y2="{ty:.1f}" stroke="{dark}" stroke-width="16" stroke-linecap="round"/>'
                 f'<circle cx="{tx:.1f}" cy="{ty:.1f}" r="{bulb:.1f}" fill="{acc}"/>')
    # ears
    etype, esz = d[12] >> 6, lerp(28, 62, d[12] & 63, 63)
    ey = hy0 + HH * .5
    for s in (-1, 1):
        ex = cx + s * HW / 2
        if etype == 0:
            g.append(f'<rect x="{ex - (esz * .55 if s > 0 else esz * .45):.1f}" y="{ey - esz:.1f}" width="{esz:.1f}" height="{esz * 2:.1f}" rx="{esz * .3:.1f}" fill="{dark}"/>')
        elif etype == 1:
            g.append(f'<circle cx="{ex:.1f}" cy="{ey:.1f}" r="{esz:.1f}" fill="{dark}"/><circle cx="{ex + s * esz * .25:.1f}" cy="{ey:.1f}" r="{esz * .45:.1f}" fill="{acc}"/>')
        elif etype == 2:
            g.append(f'<path d="M{ex:.1f} {ey - esz:.1f} L{ex + s * esz * 1.1:.1f} {ey - esz * 1.6:.1f} L{ex + s * esz * .9:.1f} {ey + esz * .6:.1f} L{ex:.1f} {ey + esz * .9:.1f} Z" fill="{dark}"/>')
        else:
            for k in range(3):
                g.append(f'<rect x="{ex - (0 if s > 0 else esz * .9) :.1f}" y="{ey - esz + k * esz * .7:.1f}" width="{esz * .9:.1f}" height="{esz * .4:.1f}" rx="6" fill="{dark}"/>')
    # head
    g.append(f'<rect x="{cx - HW / 2:.1f}" y="{hy0:.1f}" width="{HW:.1f}" height="{HH:.1f}" rx="{HR:.1f}" fill="{body}" stroke="{dark}" stroke-width="10"/>')
    # eyes
    eshape, esize = d[6] >> 6, lerp(34, 70, d[6] & 63, 63)
    sp_lo = esize + 10                                   # eyes never overlap
    sp_hi = max(sp_lo + 40, HW / 2 - esize - 18)         # ...and the range always has room for 64 steps
    sp = lerp(sp_lo, sp_hi, d[7] >> 2, 63)
    gaze = [(0, -1), (1, 0), (0, 1), (-1, 0)][d[7] & 3]
    eyy = hy0 + HH * .44
    if eshape == 2:   # visor
        g.append(f'<rect x="{cx - sp - esize:.1f}" y="{eyy - esize * .55:.1f}" width="{2 * (sp + esize):.1f}" height="{esize * 1.1:.1f}" rx="{esize * .55:.1f}" fill="{light}"/>')
        g.append(f'<circle cx="{cx + gaze[0] * sp * .6:.1f}" cy="{eyy + gaze[1] * esize * .15:.1f}" r="{esize * .38:.1f}" fill="{dark}"/>')
    else:
        for s in (-1, 1):
            ex = cx + s * sp
            if eshape == 0:
                g.append(f'<circle cx="{ex:.1f}" cy="{eyy:.1f}" r="{esize:.1f}" fill="{light}"/>')
            elif eshape == 1:
                g.append(f'<rect x="{ex - esize:.1f}" y="{eyy - esize * .8:.1f}" width="{esize * 2:.1f}" height="{esize * 1.6:.1f}" rx="{esize * .3:.1f}" fill="{light}"/>')
            else:
                g.append(f'<ellipse cx="{ex:.1f}" cy="{eyy:.1f}" rx="{esize * .75:.1f}" ry="{esize * 1.05:.1f}" fill="{light}"/>')
            g.append(f'<circle cx="{ex + gaze[0] * esize * .35:.1f}" cy="{eyy + gaze[1] * esize * .35:.1f}" r="{esize * .45:.1f}" fill="{dark}"/>')
    # cheeks
    glow, csz = ((d[30] >> 4) + 1) / 16, lerp(18, 36, d[30] & 15, 15)   # always drawn: 16 strengths
    if True:
        for s in (-1, 1):
            g.append(f'<circle cx="{cx + s * (sp + esize * .6):.1f}" cy="{eyy + esize + csz * .6:.1f}" r="{csz:.1f}" fill="{acc}" opacity="{.12 + glow * .6:.3f}"/>')
    # mouth grille: 8 slots, lit or dark
    mw_hi = max(180, min(290, HW - 2 * HR * .6 - 40))   # range scales with the head, never collapses
    MW = lerp(110, mw_hi, d[9])
    my = hy0 + HH * .76
    g.append(f'<rect x="{cx - MW / 2 - 10:.1f}" y="{my - 24:.1f}" width="{MW + 20:.1f}" height="48" rx="16" fill="{dark}"/>')
    for k in range(8):
        on = (d[8] >> (7 - k)) & 1
        g.append(f'<rect x="{cx - MW / 2 + k * MW / 8 + 3:.1f}" y="{my - 15:.1f}" width="{MW / 8 - 6:.1f}" height="30" rx="5" fill="{light if on else dim}"/>')
    g.append('</g>')
    out += g
    out.append('</g></svg>\n')
    return "".join(out)

if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    sys.stdout.write(robot(sys.argv[1]))
