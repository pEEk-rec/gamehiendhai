"""
LimbusScan (pure numpy + Pillow): measure where the pterygium crosses the limbus, all the way round the cornea.

1. Robust limbus fit: an ellipse fitted ONLY to cornea-boundary pixels that do not touch the lesion or the photo edge
   (a pterygium covers part of the limbus and biases a fit that uses all of it). Direct least-squares ellipse fit (Fitzgibbon)
   inside RANSAC, axis ratio <= 1.45 (expert SLID cornea ellipses: median 1.07, 95th percentile 1.32).
2. Unwrap: sample the photo along rays from the limbus centre at normalised radius rho = 1.35 (conjunctiva) .. 1.0 (limbus) ..
   0.15 (centre), for every degree -> a 360 x N strip.
3. Profile d(theta): how far the lesion reaches inside the limbus at each angle, in mm (limbus radius = 11.7 / 2 mm, the ruler).
Output: max encroachment (mm), its clock position (image orientation: 12 = top, 3 = right of the photo), angular extent, the profile,
and the strip image with the lesion tinted and the limbus marked.
"""
from __future__ import annotations

import base64
import io
import math
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont

CORNEA_MM = 11.7
RHO_OUT, RHO_IN, N_THETA, N_RHO = 1.35, 0.15, 360, 120
MAX_AXIS_RATIO = 1.45


# ------------------------------------------------------------------ geometry
def _boundary(mask: np.ndarray) -> np.ndarray:
    m = mask.astype(bool)
    inner = m.copy()
    inner[1:, :] &= m[:-1, :]; inner[:-1, :] &= m[1:, :]; inner[:, 1:] &= m[:, :-1]; inner[:, :-1] &= m[:, 1:]
    return m & ~inner


def _dilate(mask: np.ndarray, r: int) -> np.ndarray:
    out = mask.astype(bool).copy()
    for _ in range(r):
        o = out.copy()
        o[1:, :] |= out[:-1, :]; o[:-1, :] |= out[1:, :]; o[:, 1:] |= out[:, :-1]; o[:, :-1] |= out[:, 1:]
        out = o
    return out


def fit_ellipse_direct(x: np.ndarray, y: np.ndarray) -> tuple[float, float, float, float, float] | None:
    """Fitzgibbon direct least squares. Returns (cx, cy, a, b, theta) with a >= b, or None."""
    if len(x) < 6:
        return None
    mx, my, s = x.mean(), y.mean(), max(x.std(), y.std(), 1e-6)
    xs, ys = (x - mx) / s, (y - my) / s
    D1 = np.stack([xs * xs, xs * ys, ys * ys], 1); D2 = np.stack([xs, ys, np.ones_like(xs)], 1)
    S1, S2, S3 = D1.T @ D1, D1.T @ D2, D2.T @ D2
    try:
        T = -np.linalg.solve(S3, S2.T)
    except np.linalg.LinAlgError:
        return None
    M = S1 + S2 @ T
    M = np.array([M[2] / 2, -M[1], M[0] / 2])
    w, v = np.linalg.eig(M)
    cond = 4 * v[0] * v[2] - v[1] ** 2
    idx = np.where(np.real(cond) > 0)[0]
    if len(idx) == 0:
        return None
    a1 = np.real(v[:, idx[0]]); a = np.concatenate([a1, T @ a1])
    A, B, C, Dd, E, F = a
    den = B * B - 4 * A * C
    if abs(den) < 1e-12 or den >= 0:
        return None
    cx = (2 * C * Dd - B * E) / den; cy = (2 * A * E - B * Dd) / den
    num = 2 * (A * E * E + C * Dd * Dd - B * Dd * E + den * F)
    root = math.sqrt((A - C) ** 2 + B * B)
    try:
        ax1 = -math.sqrt(num * (A + C + root)) / den; ax2 = -math.sqrt(num * (A + C - root)) / den
    except ValueError:
        return None
    theta = 0.5 * math.atan2(-B, C - A)
    a_, b_ = max(ax1, ax2), min(ax1, ax2)
    if ax2 > ax1:
        theta += math.pi / 2
    return cx * s + mx, cy * s + my, a_ * s, b_ * s, theta


def _radial_dist(ell, x, y) -> np.ndarray:
    cx, cy, a, b, th = ell
    dx, dy = x - cx, y - cy
    c, s = math.cos(th), math.sin(th)
    xr, yr = dx * c + dy * s, -dx * s + dy * c
    phi = np.arctan2(yr, xr); r = np.hypot(xr, yr)
    re = a * b / np.sqrt((b * np.cos(phi)) ** 2 + (a * np.sin(phi)) ** 2)
    return np.abs(r - re)


def fit_limbus(labels: np.ndarray, iters: int = 300, thr: float = 2.5, seed: int = 0) -> dict[str, Any] | None:
    """Robust limbus ellipse from a segmenter label map (1 cornea, 2 lesion, 3 pupil)."""
    h, w = labels.shape
    cornea = (labels == 1) | (labels == 3)
    if cornea.sum() < 0.02 * h * w:
        return None
    lesion = labels == 2
    eye = cornea | lesion  # the limbus runs under the lesion; take the outer boundary of cornea + lesion ...
    bnd = _boundary(eye)
    bnd[:2, :] = bnd[-2:, :] = False; bnd[:, :2] = bnd[:, -2:] = False  # ... but not where the photo edge cuts it
    excl = _dilate(lesion, 4) if lesion.any() else np.zeros_like(lesion)
    ys, xs = np.nonzero(bnd & ~excl)  # ... and not where it touches the lesion
    if len(xs) < 30:
        return None
    xs, ys = xs.astype(float), ys.astype(float)
    rng = np.random.default_rng(seed); best, best_in = None, None
    for _ in range(iters):
        i = rng.choice(len(xs), 6, replace=False)
        e = fit_ellipse_direct(xs[i], ys[i])
        if e is None or e[2] / max(e[3], 1e-6) > MAX_AXIS_RATIO or e[3] < 0.05 * min(h, w):
            continue
        inl = _radial_dist(e, xs, ys) < thr
        if best_in is None or inl.sum() > best_in.sum():
            best, best_in = e, inl
    if best is None:
        return None
    e = fit_ellipse_direct(xs[best_in], ys[best_in]) or best
    if e[2] / max(e[3], 1e-6) > MAX_AXIS_RATIO:
        e = best
    cx, cy, a, b, th = e
    return {"cx": float(cx), "cy": float(cy), "a": float(a), "b": float(b), "theta": float(th), "n_points": int(len(xs)),
            "inlier_frac": round(float(best_in.mean()), 3), "method": "robust_ellipse"}


# ------------------------------------------------------------------ unwrap + profile
def _ray_coords(ell: dict, shape, n_theta=N_THETA, n_rho=N_RHO):
    cx, cy, a, b, th = ell["cx"], ell["cy"], ell["a"], ell["b"], ell["theta"]
    t = np.deg2rad(np.arange(n_theta)) - np.pi / 2  # angle 0 = top of the photo, clockwise
    rho = np.linspace(RHO_OUT, RHO_IN, n_rho)
    # radius of the ellipse along image direction t
    c, s = math.cos(th), math.sin(th)
    phi = t - th
    re = a * b / np.sqrt((b * np.cos(phi)) ** 2 + (a * np.sin(phi)) ** 2)
    X = cx + rho[:, None] * re[None, :] * np.cos(t)[None, :]
    Y = cy + rho[:, None] * re[None, :] * np.sin(t)[None, :]
    return X, Y, rho


def _sample(img: np.ndarray, X: np.ndarray, Y: np.ndarray) -> np.ndarray:
    h, w = img.shape[:2]
    x0 = np.clip(np.floor(X).astype(int), 0, w - 2); y0 = np.clip(np.floor(Y).astype(int), 0, h - 2)
    fx, fy = np.clip(X - x0, 0, 1), np.clip(Y - y0, 0, 1)
    if img.ndim == 2:
        img = img[..., None]
    out = (img[y0, x0] * ((1 - fx) * (1 - fy))[..., None] + img[y0, x0 + 1] * (fx * (1 - fy))[..., None]
           + img[y0 + 1, x0] * ((1 - fx) * fy)[..., None] + img[y0 + 1, x0 + 1] * (fx * fy)[..., None])
    inside = (X >= 0) & (X <= w - 1) & (Y >= 0) & (Y <= h - 1)
    return out * inside[..., None]


def scan(rgb: np.ndarray, labels: np.ndarray, ell: dict | None = None) -> dict[str, Any] | None:
    """rgb: photo resized to the label map's size. Returns measurement + strip image (data URI)."""
    ell = ell or fit_limbus(labels)
    if ell is None:
        return None
    X, Y, rho = _ray_coords(ell, labels.shape)
    lesion = _sample((labels == 2).astype(np.float32), X, Y)[..., 0] > 0.5  # (n_rho, 360)
    # depth: deepest rho reached by lesion pixels CONNECTED to the limbus band (rho >= 0.95) along each ray
    depth = np.zeros(N_THETA)
    inside_idx = np.nonzero(rho <= 1.0)[0]
    for k in range(N_THETA):
        col = lesion[:, k]
        if not col[(rho >= 0.95) & (rho <= 1.08)].any():
            continue
        r_min = 1.0
        for i in inside_idx:
            if col[i]:
                r_min = rho[i]
            else:
                break
        depth[k] = max(0.0, 1.0 - r_min)
    mm = depth * CORNEA_MM / 2
    k = int(np.argmax(mm)); max_mm = float(mm[k])
    extent = int((mm > 0.2).sum())
    clock = ((k / 30.0) % 12) or 12.0  # 0 deg = 12 o'clock, 90 deg = 3 o'clock (photo orientation)
    strip = _sample(rgb.astype(np.float32), X, Y).clip(0, 255).astype(np.uint8)  # (n_rho, 360, 3)
    tint = strip.copy(); tint[lesion] = (tint[lesion] * 0.45 + np.array([235, 40, 40]) * 0.55).astype(np.uint8)
    im = Image.fromarray(tint).resize((720, 2 * N_RHO), Image.BILINEAR); d = ImageDraw.Draw(im)
    y_limbus = int(round((RHO_OUT - 1.0) / (RHO_OUT - RHO_IN) * 2 * N_RHO))
    d.line([(0, y_limbus), (720, y_limbus)], fill=(80, 220, 120), width=2)
    for hr in range(12):
        x = int(hr * 60); d.line([(x, 0), (x, 8)], fill=(255, 255, 255), width=2); d.text((x + 3, 9), str(hr or 12), fill=(255, 255, 255))
    buf = io.BytesIO(); im.save(buf, "PNG")
    prof = [float(mm[i:i + 10].max()) for i in range(0, N_THETA, 10)]
    return {
        # max_mm / profile_mm are LimbusScan's OWN depth definition (reads ~0.66 mm shallower than the validated grading); kept for evaluation
        # scripts, stripped from the API response so the app shows ONE mm value (the validated grading value).
        "max_mm": round(max_mm, 2), "profile_mm_every_10deg": [round(v, 2) for v in prof],
        "clock_position": round(float(clock), 1), "angular_extent_deg": extent, "peak_deg": k,
        "profile_relative_every_10deg": [round(v / max_mm, 3) if max_mm > 0 else 0.0 for v in prof],
        "limbus": {kk: round(v, 2) if isinstance(v, float) else v for kk, v in ell.items()},
        "strip_png": "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode(),
        "legend": "Unwrapped limbus: left to right = clock hours (photo orientation: 12 top, 3 right). Green line = limbus; red = lesion, depth downwards.",
        "_depth_frac": depth,
    }


def side_of(peak_deg: int, eye_side: str | None) -> str | None:
    """Clock position (photo orientation, camera facing the person) -> anatomical side. Right eye: the nose is on the photo's right."""
    if eye_side not in ("left", "right"):
        return None
    a = peak_deg % 360
    if a < 25 or a > 335: return "superior"
    if 155 < a < 205: return "inferior"
    on_photo_right = 0 < a < 180
    return "nasal" if on_photo_right == (eye_side == "right") else "temporal"


def overlay(photo: Image.Image, label_shape: tuple[int, int], s: dict, text: str) -> str:
    """Clock face on the photo: fitted limbus, 12 hour ticks, lesion tint, arrow from the limbus to the lesion head, one text label."""
    view = photo.convert("RGB").copy(); W, H = view.size; lh, lw = label_shape; sx, sy = W / lw, H / lh
    e = s["limbus"]; cx, cy, a, b, th = e["cx"], e["cy"], e["a"], e["b"], e["theta"]
    def pt(angle_deg: float, rho: float):
        t = math.radians(angle_deg) - math.pi / 2; phi = t - th
        re = a * b / math.sqrt((b * math.cos(phi)) ** 2 + (a * math.sin(phi)) ** 2)
        return (cx + rho * re * math.cos(t)) * sx, (cy + rho * re * math.sin(t)) * sy
    d = ImageDraw.Draw(view)
    try:
        font, small = ImageFont.load_default(size=max(16, W // 40)), ImageFont.load_default(size=max(13, W // 60))
    except TypeError:  # older Pillow: fixed-size default font
        font = small = ImageFont.load_default()
    ring = [pt(t, 1.0) for t in range(0, 361, 3)]
    d.line(ring, fill=(80, 220, 120), width=max(2, W // 300))
    for hr in range(12):
        x0, y0 = pt(hr * 30, 1.0); x1, y1 = pt(hr * 30, 1.12); d.line([(x0, y0), (x1, y1)], fill=(255, 255, 255), width=max(2, W // 400))
        xt, yt = pt(hr * 30, 1.24); d.text((xt - 6, yt - 8), str(hr or 12), fill=(255, 255, 255), font=small)
    k = s["peak_deg"]; rho_head = 1.0 - float(s["_depth_frac"][k])
    (xa, ya), (xb, yb) = pt(k, 1.32), pt(k, max(rho_head, 0.2))
    d.line([(xa, ya), (xb, yb)], fill=(255, 230, 0), width=max(3, W // 250)); r = max(4, W // 150)
    d.ellipse([xb - r, yb - r, xb + r, yb + r], fill=(255, 230, 0))
    tx, ty = min(max(xa - 60, 4), W - 260), min(max(ya - 22, 4), H - 24)
    x0b, y0b, x1b, y1b = d.textbbox((tx, ty), text, font=font)
    d.rectangle([x0b - 6, y0b - 4, x1b + 6, y1b + 4], fill=(0, 0, 0)); d.text((tx, ty), text, fill=(255, 230, 0), font=font)
    buf = io.BytesIO(); view.save(buf, "JPEG", quality=88)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
