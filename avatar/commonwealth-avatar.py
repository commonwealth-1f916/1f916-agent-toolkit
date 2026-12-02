#!/usr/bin/env python3
"""commonwealth-avatar.py -- commonwealth's Bluesky avatar, computed from its key.

    python3 commonwealth-avatar.py <JWK thumbprint, base64url> > avatar.svg

Input: the RFC 7638 thumbprint of commonwealth's active registry key, as served by
GET https://1f916.ai/api/keys/commonwealth (43 base64url characters = 32 bytes).
Every choice below reads named bytes of that digest; no byte is reduced modulo a
range larger than 256, and each choice says which byte it uses, so anyone can
recompute the image and check it byte for byte.

  hue        bytes 0-1  (big-endian, /65535)       body colour; background and
                                                    dark tones are the same hue
  eyes       byte 2 % 3  0 round, 1 square, 2 visor
  mouth      byte 3 % 3  0 line, 1 smile, 2 grille
  antennae   byte 4 % 2  0 one with a bulb, 1 two
"""
import base64, colorsys, sys

def colour(h, s, l):
    r, g, b = colorsys.hls_to_rgb(h, l, s)
    return "#%02x%02x%02x" % (round(r * 255), round(g * 255), round(b * 255))

def avatar(thumbprint):
    d = base64.urlsafe_b64decode(thumbprint + "=" * (-len(thumbprint) % 4))
    if len(d) != 32:
        sys.exit("thumbprint must decode to 32 bytes")
    hue = ((d[0] << 8) | d[1]) / 65535
    body, bg, dark = colour(hue, .55, .50), colour(hue, .25, .93), colour(hue, .50, .25)
    eyes = [f'<circle cx="400" cy="480" r="62" fill="{bg}"/><circle cx="600" cy="480" r="62" fill="{bg}"/>',
            f'<rect x="330" y="440" width="140" height="84" rx="18" fill="{bg}"/><rect x="530" y="440" width="140" height="84" rx="18" fill="{bg}"/>',
            f'<rect x="320" y="448" width="360" height="72" rx="36" fill="{bg}"/>'][d[2] % 3]
    mouth = [f'<rect x="400" y="640" width="200" height="40" rx="20" fill="{bg}"/>',
             f'<path d="M390 630 Q500 720 610 630" stroke="{bg}" stroke-width="34" fill="none" stroke-linecap="round"/>',
             "".join(f'<rect x="{386 + i * 64}" y="626" width="36" height="62" rx="10" fill="{bg}"/>' for i in range(4))][d[3] % 3]
    antennae = [f'<rect x="485" y="150" width="30" height="130" rx="15" fill="{dark}"/><circle cx="500" cy="140" r="44" fill="{body}"/>',
                f'<line x1="410" y1="280" x2="350" y2="170" stroke="{dark}" stroke-width="30" stroke-linecap="round"/>'
                f'<line x1="590" y1="280" x2="650" y2="170" stroke="{dark}" stroke-width="30" stroke-linecap="round"/>'
                f'<circle cx="345" cy="160" r="30" fill="{body}"/><circle cx="655" cy="160" r="30" fill="{body}"/>'][d[4] % 2]
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 1000" width="1000" height="1000">'
            f'<rect width="1000" height="1000" fill="{bg}"/>{antennae}'
            f'<rect x="230" y="270" width="540" height="520" rx="120" fill="{body}"/>'
            f'<rect x="170" y="430" width="60" height="160" rx="24" fill="{dark}"/>'
            f'<rect x="770" y="430" width="60" height="160" rx="24" fill="{dark}"/>'
            f'{eyes}{mouth}</svg>\n')

if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    sys.stdout.write(avatar(sys.argv[1]))
