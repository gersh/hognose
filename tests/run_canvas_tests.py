#!/usr/bin/env python3
"""Canvas drawing against Chromium: the same drawings by jspage (`--fonts`) and by Chromium
(Playwright): text in the same fonts (DejaVu, which Chromium is given with @font-face),
gradients, and images (`drawImage`, patterns) of a picture made here.

    python3 tests/run_canvas_tests.py [-v]

Each case draws on a 240x80 canvas and is compared channel by channel (RGBA): the share of
values within 32 of Chromium's (of 255), which must be at least 99%. measureText's numbers for a set of
strings and fonts are compared too: the width within 0.1 px, the bounding boxes within 1 px.
"""
import base64, json, os, struct, subprocess, sys, tempfile, zlib

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..')
JSPAGE = os.path.join(ROOT, 'bazel-bin', 'jspage', 'jspage')
ENGINE = os.path.join(ROOT, 'jsdom', 'engine', 'engine.wasm')
FONTS = os.path.abspath(os.path.join(ROOT, 'third_party', 'dejavu'))
W, H = 240, 80

# (name, drawing): `F` names the families, as each browser has them.
CASES = [
    ('sans, filled', "x.font = '20px ' + F.sans; x.fillText('Hello, world', 10, 40);"),
    ('serif bold', "x.font = 'bold 28px ' + F.serif; x.fillText('Typography', 8, 50);"),
    ('monospace', "x.font = '16px ' + F.mono; x.fillText('let x = 42;', 6, 30);"),
    ('kerning', "x.font = '36px ' + F.sans; x.fillText('AVAWAY To', 4, 55);"),
    ('centered and right', "x.font = '18px ' + F.sans; x.textAlign = 'center'; x.fillText('center', 120, 25);"
     " x.textAlign = 'right'; x.fillText('right', 236, 60);"),
    ('baselines', "x.font = '14px ' + F.sans; for (const [i, b] of ['top', 'middle', 'alphabetic', 'bottom'].entries())"
     " { x.textBaseline = b; x.fillText(b, 4 + i * 58, 40); }"),
    ('colour and alpha', "x.font = 'bold 30px ' + F.serif; x.fillStyle = 'rgba(0, 0, 255, 0.5)'; x.fillText('Blue', 10, 50);"),
    ('colours of every kind', "for (const [i, c] of ['oklch(.7 .2 150)', 'lab(60 40 -40 / .5)', 'color(display-p3 1 0 0)', 'hwb(200 10% 20%)',"
     " 'color-mix(in oklch, red, blue)', 'rgb(from teal b g r)', 'color-mix(in srgb, light-dark(red, lime), white)', 'canvastext', 'rebeccapurple']"
     ".entries()) { x.fillStyle = c; x.fillRect(4 + i * 26, 10, 22, 60); }"),
    ('colours that a canvas refuses', "x.fillStyle = '#0a0'; for (const c of ['light-dark(red, blue)', 'contrast-color(red)', 'accentcolor', 'AccentColorText', '-webkit-link', '-webkit-activelink', '-webkit-focus-ring-color', 'var(--x)', 'inherit', 'red icc-color(x)', 'rgb(1 2)'])"
     " x.fillStyle = c; x.fillRect(10, 10, 100, 60); x.fillStyle = 'currentcolor'; x.fillRect(120, 10, 100, 60);"),
    ('gradient of modern colours', "const g = x.createLinearGradient(0, 0, 240, 0); g.addColorStop(0, 'oklch(.7 .2 30)'); g.addColorStop(1, 'lab(40 -30 -40)');"
     " x.fillStyle = g; x.fillRect(0, 0, 240, 80);"),
    ('gradient of old and modern colours, one see-through', "const g = x.createLinearGradient(0, 0, 240, 0); g.addColorStop(0, 'red'); g.addColorStop(.6, 'color(srgb 0 .5 .5 / .3)'); g.addColorStop(1, 'blue');"
     " x.fillStyle = g; x.fillRect(0, 0, 240, 80);"),
    ('stroked', "x.font = 'bold 40px ' + F.sans; x.lineWidth = 1.5; x.strokeText('Ring', 20, 60);"),
    ('rotated', "x.font = '18px ' + F.sans; x.translate(120, 40); x.rotate(-0.3); x.fillText('Rotated', -35, 6);"),
    ('scaled', "x.font = '12px ' + F.serif; x.scale(2, 1.5); x.fillText('wide', 10, 30);"),
    ('maxWidth', "x.font = '24px ' + F.sans; x.fillText('Squeezed into less', 10, 45, 120);"),
    ('accents and Greek', "x.font = '20px ' + F.serif; x.fillText('Café ñ Ωμέγα', 8, 45);"),
    ('linear gradient', "const g = x.createLinearGradient(10, 0, 230, 0); g.addColorStop(0, 'red');"
     " g.addColorStop(0.5, 'rgba(0, 255, 0, 0.5)'); g.addColorStop(1, 'blue'); x.fillStyle = g; x.fillRect(0, 0, 240, 80);"),
    ('diagonal gradient, rotated', "const g = x.createLinearGradient(0, 0, 60, 40); g.addColorStop(0, '#fff');"
     " g.addColorStop(1, '#000'); x.translate(120, 40); x.rotate(0.5); x.fillStyle = g; x.fillRect(-60, -30, 120, 60);"),
    ('radial gradient', "const g = x.createRadialGradient(120, 40, 5, 120, 40, 60); g.addColorStop(0, 'yellow');"
     " g.addColorStop(1, 'rgba(255, 0, 0, 0)'); x.fillStyle = g; x.fillRect(0, 0, 240, 80);"),
    ('two-circle radial', "const g = x.createRadialGradient(60, 30, 10, 140, 40, 70); g.addColorStop(0, 'white');"
     " g.addColorStop(0.3, 'orange'); g.addColorStop(1, 'navy'); x.fillStyle = g; x.fillRect(0, 0, 240, 80);"),
    ('cone outside the circles', "const g = x.createRadialGradient(40, 40, 30, 100, 40, 10); g.addColorStop(0, 'red');"
     " g.addColorStop(1, 'blue'); x.fillStyle = g; x.fillRect(0, 0, 240, 80);"),
    ('conic gradient', "const g = x.createConicGradient(0.3, 120, 40); g.addColorStop(0, 'red'); g.addColorStop(0.5, 'lime');"
     " g.addColorStop(1, 'red'); x.fillStyle = g; x.beginPath(); x.arc(120, 40, 38, 0, 7); x.fill();"),
    ('gradient stroke and text', "const g = x.createLinearGradient(0, 0, 240, 0); g.addColorStop(0, 'green');"
     " g.addColorStop(1, 'purple'); x.strokeStyle = g; x.lineWidth = 6; x.strokeRect(10, 10, 220, 60);"
     " x.fillStyle = g; x.font = 'bold 30px ' + F.sans; x.fillText('Gradient', 40, 52);"),
    ('drawImage at its size', "x.drawImage(IMG, 10, 10); x.drawImage(IMG, 40.5, 10.25);"),
    ('drawImage scaled up, smoothed', "x.drawImage(IMG, 0, 0, 160, 80);"),
    ('drawImage scaled up, not smoothed', "x.imageSmoothingEnabled = false; x.drawImage(IMG, 0, 0, 160, 80);"),
    ('drawImage scaled down', "x.drawImage(IMG, 10, 10, 8, 6); x.drawImage(IMG, 30, 10, 12, 9);"),
    ('drawImage rotated', "x.translate(120, 40); x.rotate(0.6); x.drawImage(IMG, -40, -30, 80, 60);"),
    ('drawImage part, flipped', "x.drawImage(IMG, 4, 2, 8, 6, 100, 10, 64, 48); x.scale(-1, 1); x.drawImage(IMG, -90, 10, 48, 36);"),
    ('drawImage half alpha', "x.fillStyle = 'teal'; x.fillRect(0, 0, 240, 80); x.globalAlpha = 0.5; x.drawImage(IMG, 20, 5, 140, 70);"),
    ('pattern', "x.fillStyle = x.createPattern(IMG, 'repeat'); x.fillRect(0, 0, 240, 80);"),
    ('pattern repeat-x, transformed', "const p = x.createPattern(IMG, 'repeat-x'); p.setTransform({a: 2, b: 0, c: 0, d: 2, e: 5, f: 20});"
     " x.fillStyle = p; x.fillRect(0, 0, 240, 80);"),
    ('pattern no-repeat in a circle', "x.fillStyle = x.createPattern(IMG, 'no-repeat'); x.translate(30, 10); x.scale(3, 3);"
     " x.beginPath(); x.arc(8, 6, 9, 0, 7); x.fill();"),
    ('a canvas drawn on another', "const d = document.createElement('canvas'); d.width = 30; d.height = 20;"
     " const y = d.getContext('2d'); y.fillStyle = 'orange'; y.fillRect(0, 0, 30, 20); y.drawImage(IMG, 5, 4);"
     " x.rotate(0.2); x.drawImage(d, 60, 0, 90, 60);"),
    ('clip to a circle', "x.beginPath(); x.arc(120, 40, 35, 0, 7); x.clip(); x.fillStyle = 'crimson'; x.fillRect(0, 0, 240, 80);"
     " x.fillStyle = 'gold'; x.fillRect(100, 0, 20, 80);"),
    ('clips intersect, then restore', "x.save(); x.rect(20, 10, 120, 50); x.clip(); x.beginPath(); x.arc(140, 40, 40, 0, 7); x.clip();"
     " x.fillStyle = 'navy'; x.fillRect(0, 0, 240, 80); x.restore(); x.fillStyle = 'rgba(0, 128, 0, 0.5)'; x.fillRect(150, 30, 80, 40);"),
    ('clip, rotated, then image and text', "x.translate(120, 40); x.rotate(0.4); x.beginPath(); x.rect(-60, -25, 120, 50); x.clip();"
     " x.setTransform(1, 0, 0, 1, 0, 0); x.drawImage(IMG, 0, 0, 240, 80); x.font = 'bold 40px ' + F.sans; x.fillText('Clipped', 40, 55);"),
    ('clearRect in a clip', "x.fillStyle = 'black'; x.fillRect(0, 0, 240, 80); x.beginPath(); x.arc(60, 40, 30, 0, 7); x.clip(); x.clearRect(0, 0, 240, 80);"),
    ('miter joins', "x.lineWidth = 10; x.beginPath(); x.moveTo(10, 70); x.lineTo(40, 10); x.lineTo(70, 70); x.lineTo(110, 30);"
     " x.lineTo(150, 60); x.lineTo(230, 20); x.stroke();"),
    ('a miter past its limit, bevel and round', "x.lineWidth = 12; x.miterLimit = 3; x.beginPath(); x.moveTo(10, 70); x.lineTo(30, 10);"
     " x.lineTo(50, 70); x.stroke(); x.lineJoin = 'bevel'; x.beginPath(); x.moveTo(80, 70); x.lineTo(110, 15); x.lineTo(140, 70); x.stroke();"
     " x.lineJoin = 'round'; x.beginPath(); x.moveTo(170, 70); x.lineTo(200, 15); x.lineTo(230, 70); x.stroke();"),
    ('a closed miter path and square caps', "x.lineWidth = 8; x.strokeRect(20, 15, 80, 50); x.lineCap = 'square';"
     " x.beginPath(); x.moveTo(130, 20); x.lineTo(220, 20); x.moveTo(130, 60); x.lineTo(200, 40); x.stroke();"),
    ('dashes', "x.lineWidth = 3; x.setLineDash([12, 6]); x.beginPath(); x.moveTo(10, 15); x.lineTo(230, 15); x.stroke();"
     " x.lineDashOffset = 5; x.setLineDash([4, 3, 10, 3]); x.beginPath(); x.moveTo(10, 35); x.lineTo(120, 75); x.lineTo(230, 35); x.stroke();"),
    ('dashed circle, round caps', "x.lineWidth = 6; x.lineCap = 'round'; x.setLineDash([0, 12]); x.beginPath(); x.arc(60, 40, 30, 0, 2 * Math.PI); x.stroke();"
     " x.lineCap = 'butt'; x.setLineDash([20, 8]); x.strokeRect(120, 10, 100, 60);"),
    ('scaled dashes', "x.scale(2, 2); x.setLineDash([5, 5]); x.lineWidth = 2; x.beginPath(); x.moveTo(5, 10); x.lineTo(115, 10);"
     " x.quadraticCurveTo(60, 60, 5, 30); x.stroke();"),
    ('source-in', "x.fillStyle = 'rgba(0, 90, 200, 0.8)'; x.fillRect(20, 10, 120, 60); x.drawImage(IMG, 150, 10, 64, 48);"
     " x.globalCompositeOperation = 'source-in'; x.fillStyle = 'rgba(230, 120, 20, 0.7)'; x.beginPath(); x.arc(110, 40, 32, 0, 7);"
     " x.arc(190, 30, 25, 0, 7); x.fill();"),
    ('source-out', "x.fillStyle = 'rgba(0, 90, 200, 0.8)'; x.fillRect(20, 10, 120, 60); x.drawImage(IMG, 150, 10, 64, 48);"
     " x.globalCompositeOperation = 'source-out'; x.fillStyle = 'rgba(230, 120, 20, 0.7)'; x.beginPath(); x.arc(110, 40, 32, 0, 7);"
     " x.arc(190, 30, 25, 0, 7); x.fill();"),
    ('source-atop', "x.fillStyle = 'rgba(0, 90, 200, 0.8)'; x.fillRect(20, 10, 120, 60); x.drawImage(IMG, 150, 10, 64, 48);"
     " x.globalCompositeOperation = 'source-atop'; x.fillStyle = 'rgba(230, 120, 20, 0.7)'; x.beginPath(); x.arc(110, 40, 32, 0, 7);"
     " x.arc(190, 30, 25, 0, 7); x.fill();"),
    ('destination-over', "x.fillStyle = 'rgba(0, 90, 200, 0.8)'; x.fillRect(20, 10, 120, 60); x.drawImage(IMG, 150, 10, 64, 48);"
     " x.globalCompositeOperation = 'destination-over'; x.fillStyle = 'rgba(230, 120, 20, 0.7)'; x.beginPath(); x.arc(110, 40, 32, 0, 7);"
     " x.arc(190, 30, 25, 0, 7); x.fill();"),
    ('destination-in', "x.fillStyle = 'rgba(0, 90, 200, 0.8)'; x.fillRect(20, 10, 120, 60); x.drawImage(IMG, 150, 10, 64, 48);"
     " x.globalCompositeOperation = 'destination-in'; x.fillStyle = 'rgba(230, 120, 20, 0.7)'; x.beginPath(); x.arc(110, 40, 32, 0, 7);"
     " x.arc(190, 30, 25, 0, 7); x.fill();"),
    ('destination-out', "x.fillStyle = 'rgba(0, 90, 200, 0.8)'; x.fillRect(20, 10, 120, 60); x.drawImage(IMG, 150, 10, 64, 48);"
     " x.globalCompositeOperation = 'destination-out'; x.fillStyle = 'rgba(230, 120, 20, 0.7)'; x.beginPath(); x.arc(110, 40, 32, 0, 7);"
     " x.arc(190, 30, 25, 0, 7); x.fill();"),
    ('destination-atop', "x.fillStyle = 'rgba(0, 90, 200, 0.8)'; x.fillRect(20, 10, 120, 60); x.drawImage(IMG, 150, 10, 64, 48);"
     " x.globalCompositeOperation = 'destination-atop'; x.fillStyle = 'rgba(230, 120, 20, 0.7)'; x.beginPath(); x.arc(110, 40, 32, 0, 7);"
     " x.arc(190, 30, 25, 0, 7); x.fill();"),
    ('lighter', "x.fillStyle = 'rgba(0, 90, 200, 0.8)'; x.fillRect(20, 10, 120, 60); x.drawImage(IMG, 150, 10, 64, 48);"
     " x.globalCompositeOperation = 'lighter'; x.fillStyle = 'rgba(230, 120, 20, 0.7)'; x.beginPath(); x.arc(110, 40, 32, 0, 7);"
     " x.arc(190, 30, 25, 0, 7); x.fill();"),
    ('copy', "x.fillStyle = 'rgba(0, 90, 200, 0.8)'; x.fillRect(20, 10, 120, 60); x.drawImage(IMG, 150, 10, 64, 48);"
     " x.globalCompositeOperation = 'copy'; x.fillStyle = 'rgba(230, 120, 20, 0.7)'; x.beginPath(); x.arc(110, 40, 32, 0, 7);"
     " x.arc(190, 30, 25, 0, 7); x.fill();"),
    ('xor', "x.fillStyle = 'rgba(0, 90, 200, 0.8)'; x.fillRect(20, 10, 120, 60); x.drawImage(IMG, 150, 10, 64, 48);"
     " x.globalCompositeOperation = 'xor'; x.fillStyle = 'rgba(230, 120, 20, 0.7)'; x.beginPath(); x.arc(110, 40, 32, 0, 7);"
     " x.arc(190, 30, 25, 0, 7); x.fill();"),
    ('multiply', "x.fillStyle = 'rgba(0, 90, 200, 0.8)'; x.fillRect(20, 10, 120, 60); x.drawImage(IMG, 150, 10, 64, 48);"
     " x.globalCompositeOperation = 'multiply'; x.fillStyle = 'rgba(230, 120, 20, 0.7)'; x.beginPath(); x.arc(110, 40, 32, 0, 7);"
     " x.arc(190, 30, 25, 0, 7); x.fill();"),
    ('screen', "x.fillStyle = 'rgba(0, 90, 200, 0.8)'; x.fillRect(20, 10, 120, 60); x.drawImage(IMG, 150, 10, 64, 48);"
     " x.globalCompositeOperation = 'screen'; x.fillStyle = 'rgba(230, 120, 20, 0.7)'; x.beginPath(); x.arc(110, 40, 32, 0, 7);"
     " x.arc(190, 30, 25, 0, 7); x.fill();"),
    ('overlay', "x.fillStyle = 'rgba(0, 90, 200, 0.8)'; x.fillRect(20, 10, 120, 60); x.drawImage(IMG, 150, 10, 64, 48);"
     " x.globalCompositeOperation = 'overlay'; x.fillStyle = 'rgba(230, 120, 20, 0.7)'; x.beginPath(); x.arc(110, 40, 32, 0, 7);"
     " x.arc(190, 30, 25, 0, 7); x.fill();"),
    ('darken', "x.fillStyle = 'rgba(0, 90, 200, 0.8)'; x.fillRect(20, 10, 120, 60); x.drawImage(IMG, 150, 10, 64, 48);"
     " x.globalCompositeOperation = 'darken'; x.fillStyle = 'rgba(230, 120, 20, 0.7)'; x.beginPath(); x.arc(110, 40, 32, 0, 7);"
     " x.arc(190, 30, 25, 0, 7); x.fill();"),
    ('lighten', "x.fillStyle = 'rgba(0, 90, 200, 0.8)'; x.fillRect(20, 10, 120, 60); x.drawImage(IMG, 150, 10, 64, 48);"
     " x.globalCompositeOperation = 'lighten'; x.fillStyle = 'rgba(230, 120, 20, 0.7)'; x.beginPath(); x.arc(110, 40, 32, 0, 7);"
     " x.arc(190, 30, 25, 0, 7); x.fill();"),
    ('color-dodge', "x.fillStyle = 'rgba(0, 90, 200, 0.8)'; x.fillRect(20, 10, 120, 60); x.drawImage(IMG, 150, 10, 64, 48);"
     " x.globalCompositeOperation = 'color-dodge'; x.fillStyle = 'rgba(230, 120, 20, 0.7)'; x.beginPath(); x.arc(110, 40, 32, 0, 7);"
     " x.arc(190, 30, 25, 0, 7); x.fill();"),
    ('color-burn', "x.fillStyle = 'rgba(0, 90, 200, 0.8)'; x.fillRect(20, 10, 120, 60); x.drawImage(IMG, 150, 10, 64, 48);"
     " x.globalCompositeOperation = 'color-burn'; x.fillStyle = 'rgba(230, 120, 20, 0.7)'; x.beginPath(); x.arc(110, 40, 32, 0, 7);"
     " x.arc(190, 30, 25, 0, 7); x.fill();"),
    ('hard-light', "x.fillStyle = 'rgba(0, 90, 200, 0.8)'; x.fillRect(20, 10, 120, 60); x.drawImage(IMG, 150, 10, 64, 48);"
     " x.globalCompositeOperation = 'hard-light'; x.fillStyle = 'rgba(230, 120, 20, 0.7)'; x.beginPath(); x.arc(110, 40, 32, 0, 7);"
     " x.arc(190, 30, 25, 0, 7); x.fill();"),
    ('difference', "x.fillStyle = 'rgba(0, 90, 200, 0.8)'; x.fillRect(20, 10, 120, 60); x.drawImage(IMG, 150, 10, 64, 48);"
     " x.globalCompositeOperation = 'difference'; x.fillStyle = 'rgba(230, 120, 20, 0.7)'; x.beginPath(); x.arc(110, 40, 32, 0, 7);"
     " x.arc(190, 30, 25, 0, 7); x.fill();"),
    ('exclusion', "x.fillStyle = 'rgba(0, 90, 200, 0.8)'; x.fillRect(20, 10, 120, 60); x.drawImage(IMG, 150, 10, 64, 48);"
     " x.globalCompositeOperation = 'exclusion'; x.fillStyle = 'rgba(230, 120, 20, 0.7)'; x.beginPath(); x.arc(110, 40, 32, 0, 7);"
     " x.arc(190, 30, 25, 0, 7); x.fill();"),
    ('hue', "x.fillStyle = 'rgba(0, 90, 200, 0.8)'; x.fillRect(20, 10, 120, 60); x.drawImage(IMG, 150, 10, 64, 48);"
     " x.globalCompositeOperation = 'hue'; x.fillStyle = 'rgba(230, 120, 20, 0.7)'; x.beginPath(); x.arc(110, 40, 32, 0, 7);"
     " x.arc(190, 30, 25, 0, 7); x.fill();"),
    ('saturation', "x.fillStyle = 'rgba(0, 90, 200, 0.8)'; x.fillRect(20, 10, 120, 60); x.drawImage(IMG, 150, 10, 64, 48);"
     " x.globalCompositeOperation = 'saturation'; x.fillStyle = 'rgba(230, 120, 20, 0.7)'; x.beginPath(); x.arc(110, 40, 32, 0, 7);"
     " x.arc(190, 30, 25, 0, 7); x.fill();"),
    ('color', "x.fillStyle = 'rgba(0, 90, 200, 0.8)'; x.fillRect(20, 10, 120, 60); x.drawImage(IMG, 150, 10, 64, 48);"
     " x.globalCompositeOperation = 'color'; x.fillStyle = 'rgba(230, 120, 20, 0.7)'; x.beginPath(); x.arc(110, 40, 32, 0, 7);"
     " x.arc(190, 30, 25, 0, 7); x.fill();"),
    ('luminosity', "x.fillStyle = 'rgba(0, 90, 200, 0.8)'; x.fillRect(20, 10, 120, 60); x.drawImage(IMG, 150, 10, 64, 48);"
     " x.globalCompositeOperation = 'luminosity'; x.fillStyle = 'rgba(230, 120, 20, 0.7)'; x.beginPath(); x.arc(110, 40, 32, 0, 7);"
     " x.arc(190, 30, 25, 0, 7); x.fill();"),
    ('shadow, offset only', "x.shadowColor = 'rgba(0, 0, 0, 0.6)'; x.shadowOffsetX = 8; x.shadowOffsetY = 6; x.fillStyle = 'tomato'; x.fillRect(20, 15, 80, 40);"),
    ('shadow, blurred', "x.shadowColor = 'navy'; x.shadowBlur = 10; x.fillStyle = 'gold'; x.fillRect(30, 20, 70, 40);"
     " x.shadowBlur = 4; x.shadowOffsetX = -5; x.shadowOffsetY = 5; x.beginPath(); x.arc(170, 40, 25, 0, 7); x.fill();"),
    ('shadow of text and a stroke', "x.shadowColor = 'rgba(200, 0, 0, 0.8)'; x.shadowBlur = 6; x.shadowOffsetX = 3; x.shadowOffsetY = 3;"
     " x.font = 'bold 36px ' + F.sans; x.fillText('Shade', 10, 50); x.lineWidth = 4; x.strokeRect(150, 15, 70, 50);"),
    ('shadow of an image, transformed', "x.shadowColor = 'rgba(0, 0, 0, 0.5)'; x.shadowBlur = 12; x.shadowOffsetY = 8; x.rotate(0.1);"
     " x.drawImage(IMG, 60, 5, 96, 64);"),
    ('shadow, big blur, half alpha', "x.globalAlpha = 0.5; x.shadowColor = 'green'; x.shadowBlur = 30; x.fillStyle = 'black'; x.fillRect(90, 25, 60, 30);"),
    ('even-odd fill', "x.fillStyle = 'teal'; x.beginPath(); x.arc(60, 40, 35, 0, 7); x.arc(60, 40, 18, 0, 7); x.fill('evenodd');"
     " x.beginPath(); x.moveTo(130, 70); x.lineTo(165, 5); x.lineTo(200, 70); x.lineTo(125, 28); x.lineTo(205, 28); x.closePath(); x.fill('evenodd');"),
    ('nonzero star, even-odd clip', "x.fillStyle = 'brown'; x.beginPath(); x.moveTo(10, 70); x.lineTo(45, 5); x.lineTo(80, 70); x.lineTo(5, 28);"
     " x.lineTo(85, 28); x.closePath(); x.fill(); x.beginPath(); x.rect(120, 10, 100, 60); x.rect(145, 25, 50, 30); x.clip('evenodd');"
     " x.fillStyle = 'orange'; x.fillRect(0, 0, 240, 80);"),
    ('an operator, clipped and restored', "x.fillStyle = 'purple'; x.fillRect(0, 0, 240, 80); x.save(); x.beginPath(); x.rect(40, 0, 160, 80);"
     " x.clip(); x.globalCompositeOperation = 'copy'; x.fillStyle = 'rgba(0, 200, 0, 0.5)'; x.fillRect(80, 20, 80, 40); x.restore();"
     " x.fillStyle = 'white'; x.fillRect(0, 0, 20, 20);"),
    ('gradient at half alpha, hard stops', "const g = x.createLinearGradient(0, 0, 240, 0); g.addColorStop(0.5, 'red');"
     " g.addColorStop(0.5, 'blue'); x.globalAlpha = 0.5; x.fillStyle = g; x.fillRect(0, 0, 240, 80);"),
]

MEASURE = [
    ('20px', 'sans', 'Hello, world'), ('bold 28px', 'serif', 'Typography'), ('16px', 'mono', 'let x = 42;'),
    ('36px', 'sans', 'AVAWAY To'), ('11px', 'serif', 'small text'), ('bold 64px', 'sans', 'Big'),
    ('20px', 'serif', 'Café ñ Ωμέγα'), ('13px', 'sans', ''),
]

# Cases whose drawing is also checked as a PNG file.
FILES = [i for i, (n, _) in enumerate(CASES) if n in ('shadow, big blur, half alpha', 'shadow of an image, transformed', 'linear gradient')]

SCRIPT = """
const out = {};
const c = document.createElement('canvas'); c.width = %d; c.height = %d;
const draw = (code) => { c.width = c.width; const x = c.getContext('2d');
  new Function('x', 'F', 'IMG', code)(x, F, IMG);
  const d = x.getImageData(0, 0, c.width, c.height).data; let s = '';
  for (let i = 0; i < d.length; i++) s += (d[i] < 16 ? '0' : '') + d[i].toString(16); return s; };
out.cases = CASES.map(([n, code]) => draw(code));
// A few drawings again, as PNG files (toDataURL), to decode and compare with their pixels.
out.files = FILES.map((k) => { draw(CASES[k][1]); return c.toDataURL(); });
const x = c.getContext('2d');
out.measure = MEASURE.map(([f, fam, t]) => { x.font = f + ' ' + F[fam]; const m = x.measureText(t);
  return [m.width, m.actualBoundingBoxLeft, m.actualBoundingBoxRight, m.actualBoundingBoxAscent,
    m.actualBoundingBoxDescent, m.fontBoundingBoxAscent, m.fontBoundingBoxDescent]; });
""" % (W, H)


def picture():
    """A 16x12 PNG: colours that change across it, and a corner partly transparent."""
    w, h = 16, 12
    rows = b''
    for y in range(h):
        rows += b'\0'
        for x in range(w):
            a = 255 if x < 12 or y < 8 else 96
            rows += bytes([x * 16, y * 21, 255 - x * 8 - y * 6, a])
    def chunk(t, d):
        return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 6, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(rows)) + chunk(b'IEND', b''))


def ours():
    page = ("<script>const F = {sans: 'sans-serif', serif: 'serif', mono: 'monospace'};\n"
            "const CASES = %s, MEASURE = %s, FILES = %s;\nconst IMG = new Image(); IMG.onload = () => {\n%s\n"
            "console.log('RESULT ' + JSON.stringify(out)); }; IMG.src = 'pic.png';</script>"
            % (json.dumps(CASES), json.dumps(MEASURE), json.dumps(FILES), SCRIPT))
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'text.html')
        open(path, 'w').write(page)
        open(os.path.join(tmp, 'pic.png'), 'wb').write(picture())
        p = subprocess.run([JSPAGE, '--fuel', '80000000000', '--fonts', FONTS, '--url', 'file:///text.html', '--root', tmp + '/', ENGINE, path],
                           capture_output=True, timeout=600)
    for line in p.stdout.decode().splitlines():
        if line.startswith('RESULT '):
            return json.loads(line[7:])
    raise SystemExit('jspage printed no result: ' + p.stderr.decode()[:500])


def chromium():
    faces = ''.join("@font-face{font-family:%s;src:url(%s/%s.ttf)}" % (n, FONTS, f) + "\n"
                    for n, f in [('HS', 'DejaVuSans'), ('HS', 'DejaVuSans-Bold'), ('HR', 'DejaVuSerif'),
                                 ('HR', 'DejaVuSerif-Bold'), ('HM', 'DejaVuSansMono'), ('HM', 'DejaVuSansMono-Bold')])
    # The bold faces under the same family, with their weight.
    faces = faces.replace("DejaVuSans-Bold.ttf)}", "DejaVuSans-Bold.ttf);font-weight:bold}")
    faces = faces.replace("DejaVuSerif-Bold.ttf)}", "DejaVuSerif-Bold.ttf);font-weight:bold}")
    faces = faces.replace("DejaVuSansMono-Bold.ttf)}", "DejaVuSansMono-Bold.ttf);font-weight:bold}")
    page = ("<style>%s</style>" % faces + "".join("<p style='font-family:%s;font-weight:%s'>a</p>" % (f, w)
            for f in ('HS', 'HR', 'HM') for w in ('normal', 'bold')))
    js = """
const { chromium } = require('playwright');
(async () => {
  const b = await chromium.launch(); const p = await b.newPage();
  await p.goto('file://' + process.argv[2]);
  await p.evaluate(() => document.fonts.ready);
  const r = await p.evaluate(async (args) => { const [CASES, MEASURE, PIC, FILES] = args;
    const F = {sans: 'HS', serif: 'HR', mono: 'HM'};
    // A data: URL, which doesn't taint the canvas (a file: one would).
    const IMG = new Image(); IMG.src = PIC; await IMG.decode();
    %s
    return out; }, [%s, %s, %s, %s]);
  console.log(JSON.stringify(r)); await b.close();
})();
""" % (SCRIPT, json.dumps(CASES), json.dumps(MEASURE), json.dumps('data:image/png;base64,' + base64.b64encode(picture()).decode()), json.dumps(FILES))
    with tempfile.TemporaryDirectory() as tmp:
        html = os.path.join(tmp, 'faces.html')
        open(html, 'w').write(page)
        script = os.path.join(tmp, 'run.js')
        open(script, 'w').write(js)
        p = subprocess.run(['node', script, html], capture_output=True, timeout=300)
    if p.returncode:
        raise SystemExit('Chromium failed: ' + p.stderr.decode()[:500])
    return json.loads(p.stdout)


def files(result):
    """Decodes each toDataURL PNG with Pillow: it must give exactly the pixels getImageData gave."""
    import io
    from PIL import Image
    bad = 0
    for k, url in zip(FILES, result['files']):
        name, want = CASES[k][0], bytes.fromhex(result['cases'][k])
        ok = url.startswith('data:image/png;base64,')
        if ok:
            im = Image.open(io.BytesIO(base64.b64decode(url.split(',', 1)[1])))
            im.load()
            ok = im.mode == 'RGBA' and im.size == (W, H) and im.tobytes() == want
        bad += not ok
        print('%s  toDataURL of %-20s (%d bytes of base64)' % ('pass' if ok else 'FAIL', name, len(url)))
    return bad


def premultiplied(px):
    """Each channel as it shows: its colour times its opacity. (A colour at opacity 1 to 4 out
    of 255 is mostly rounding, and browsers round it in different orders.)"""
    out = list(px)
    for i in range(0, len(px) - 3, 4):
        for k in range(3):
            out[i + k] = (px[i + k] * px[i + 3] + 127) // 255
    return out


def main():
    verbose = '-v' in sys.argv
    a, b = ours(), chromium()
    failures = 0
    for (name, _), mine, theirs in zip(CASES, a['cases'], b['cases']):
        pa = premultiplied([int(mine[i:i + 2], 16) for i in range(0, len(mine), 2)])
        pb = premultiplied([int(theirs[i:i + 2], 16) for i in range(0, len(theirs), 2)])
        close = sum(abs(u - v) <= 32 for u, v in zip(pa, pb)) / max(1, len(pb))
        ink = sum(pb[3::4]) / 255
        ok = len(pa) == len(pb) and close >= 0.99 and ink > 0
        failures += not ok
        print('%s  %-20s %6.2f%% of pixels (Chromium covers %.0f)' % ('pass' if ok else 'FAIL', name, close * 100, ink))
    for (font, fam, text), mine, theirs in zip(MEASURE, a['measure'], b['measure']):
        width_ok = abs(mine[0] - theirs[0]) <= 0.1
        boxes_ok = all(abs(u - v) <= 1 for u, v in zip(mine[1:], theirs[1:]))
        ok = width_ok and boxes_ok
        failures += not ok
        if not ok or verbose:
            print('%s  measureText(%r) in %s %s: %s, Chromium %s' % ('pass' if ok else 'FAIL', text, font, fam,
                  [round(v, 2) for v in mine], [round(v, 2) for v in theirs]))
    failures += files(a)
    print('%d failed' % failures)
    sys.exit(1 if failures else 0)


main()
