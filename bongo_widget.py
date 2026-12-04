"""Bongo Cat that lives INSIDE the KeyPad canvas.
Head and body are drawn with pygame on an off-screen Surface (no pygame window) and shown as one
image. Arms and paws are plain canvas shapes, so they can reach the real key caps."""
import math
import time
from typing import Any, Callable, Dict

import pygame
from PIL import Image, ImageTk

from theme import BG

SCALE = 0.55                        # design size -> shown size
DESIGN_W, DESIGN_H = 400, 300       # the cat is drawn at this size, then scaled down
CAT_DX, CAT_DY = 200, 185           # cat center inside the design surface

CAT_WHITE = (255, 255, 255)
EAR_PINK = (255, 182, 193)
CHEEK_PINK = (255, 150, 175)
OUTLINE = (90, 65, 60)
OUTLINE_HEX = "#5a413c"
WHITE_HEX = "#ffffff"
PINK_HEX = "#ffb6c1"

# outline / fill = line widths in canvas pixels, paw = paw radius
THIN_INK = "#2d2d34"
THIN_WHITE = "#fffdf8"

# arm_back = kolun alttaki geniş çizgisi, arm_front = üstteki çizgi (genişlikler canvas px)
ARM_STYLES: Dict[str, Dict[str, Any]] = {
    # cat2.py: koyu konturlu kalın beyaz kol, pembe pati yastığı
    "thick": dict(arm_back=OUTLINE_HEX, arm_back_w=22, arm_front=WHITE_HEX, arm_front_w=18,
                  paw=15, paw_fill=WHITE_HEX, paw_line=OUTLINE_HEX, paw_line_w=2, pad=True,
                  bean_color=PINK_HEX, bean_offsets=((-0.46, -0.42), (0.0, -0.58), (0.46, -0.42)),
                  bean_r=0.21, grow=0.0,
                  shoulder_dx=70 * SCALE, shoulder_y=(CAT_DY + 45) * SCALE),
    # thincatarm.py: ince koyu çizgi kol, büyük pati, üstünde 3 nokta, vurunca büyür
    "thin": dict(arm_back=THIN_WHITE, arm_back_w=9, arm_front=THIN_INK, arm_front_w=3,
                 paw=20 * SCALE, paw_fill=THIN_WHITE, paw_line=THIN_INK, paw_line_w=2, pad=False,
                 bean_color=THIN_INK, bean_offsets=((-0.49, -0.49), (0.0, -0.69), (0.49, -0.49)),
                 bean_r=0.14, grow=0.25,
                 shoulder_dx=42 * SCALE, shoulder_y=(CAT_DY + 52) * SCALE),
}


def _hex_to_rgb(color):
    color = color.lstrip("#")
    return tuple(int(color[i:i + 2], 16) for i in (0, 2, 4))


class BongoCat:
    WIDTH = int(DESIGN_W * SCALE)           # 220
    HEIGHT = int(DESIGN_H * SCALE)          # 165
    FRAME_MS = 20
    PAW_SPEED = 4500.0                      # canvas pixels per second
    HOLD_MS = 110                           # a paw stays down this long after a note
    SHOULDER_DX = 38
    SHOULDER_Y = (CAT_DY + 45) * SCALE
    FACE_Y = (CAT_DY - 30) * SCALE
    REST_DX = 50

    def __init__(self, canvas, center_x, box_top, key_points, arm_style="thick"):
        """key_points: {key: (x, y)} centers of the key caps in canvas coordinates."""
        self.canvas = canvas
        self.cat_x = center_x
        self.key_points = key_points
        self.style = ARM_STYLES.get(arm_style, ARM_STYLES["thick"])
        self.alive = True
        self.running = False
        self.last_tick = 0.0

        rest_y = box_top + 6
        self.rest = {"left": (center_x - self.REST_DX, rest_y), "right": (center_x + self.REST_DX, rest_y)}
        self.paw = {side: list(pos) for side, pos in self.rest.items()}
        self.target = {side: list(pos) for side, pos in self.rest.items()}
        self.hold_until = {"left": 0.0, "right": 0.0}
        self.bounce = 0.0
        self.look_x, self.look_y = 0.0, 0.0
        self.look_target = (0.0, 0.0)
        self.mouse_follow: Callable[[], bool] = lambda: True      # KeyPad'i kuran taraf çalarken False döndürür
        self.key_look_until = 0.0
        self.key_look_point = None

        self.surface = pygame.Surface((DESIGN_W, DESIGN_H), pygame.SRCALPHA)
        self.clear_color = (*_hex_to_rgb(BG), 0)      # transparent, but with the right RGB (no dark edges)
        self.rendered_state = None
        self.photo = None
        self.image_item = None
        self.parts = {}

    # ---------- building (KeyPad calls these in the right z-order) ----------

    def create_body(self):
        """Call BEFORE the key box is created, so the box hides the lower part of the body."""
        self.image_item = self.canvas.create_image(self.cat_x - self.WIDTH / 2, 0,
                                                   anchor="nw", state="disabled")
        self._render_body()

    def create_arms(self):
        """Call AFTER the keys are created, so arms and paws are drawn on top of them."""
        canvas = self.canvas
        for side in ("left", "right"):
            back = canvas.create_line(0, 0, 0, 0, capstyle="butt", state="disabled")   # butt: the arm joins the body flat
            front = canvas.create_line(0, 0, 0, 0, capstyle="butt", state="disabled")
            paw = canvas.create_oval(0, 0, 0, 0, state="disabled")
            pad = canvas.create_oval(0, 0, 0, 0, outline="", state="disabled")
            beans = [canvas.create_oval(0, 0, 0, 0, outline="", state="disabled") for _ in range(3)]
            self.parts[side] = dict(back=back, front=front, paw=paw, pad=pad, beans=beans)
        self._apply_style()
        self._place_arms()
        self._start()

    def _apply_style(self):
        canvas, style = self.canvas, self.style
        for parts in self.parts.values():
            canvas.itemconfigure(parts["back"], fill=style["arm_back"], width=style["arm_back_w"])
            canvas.itemconfigure(parts["front"], fill=style["arm_front"], width=style["arm_front_w"])
            canvas.itemconfigure(parts["paw"], fill=style["paw_fill"], outline=style["paw_line"],
                                 width=style["paw_line_w"])
            canvas.itemconfigure(parts["pad"], fill=PINK_HEX,
                                 state="disabled" if style["pad"] else "hidden")
            for bean in parts["beans"]:
                canvas.itemconfigure(bean, fill=style["bean_color"])

    # ---------- public ----------

    def trigger(self, key):
        """Call on the UI thread for every note that is played."""
        point = self.key_points.get(key)
        if point is None or not self.alive or not self.parts:
            return
        now = time.perf_counter()
        preferred = "left" if point[0] < self.cat_x else "right"
        other = "right" if preferred == "left" else "left"
        side = preferred
        if now < self.hold_until[preferred] and now >= self.hold_until[other]:
            side = other                         # preferred paw is busy, use the free one
        self.target[side] = [point[0], point[1] - 2]
        distance = math.hypot(point[0] - self.paw[side][0], point[1] - self.paw[side][1])
        self.hold_until[side] = now + (self.HOLD_MS + distance / self.PAW_SPEED * 1000) / 1000   # varış süresi + bekleme
        self.bounce = -7.0

        self.key_look_until = now + 0.6                 # look at the pressed key for 0.6 s
        self.key_look_point = point

        if not self.running:
            self._start()

    # ---------- animation ----------

    def _start(self):
        self.running = True
        self.last_tick = time.perf_counter()
        self._tick()

    def _look_target(self, now):
        """Pressed key for a moment, otherwise the mouse pointer."""
        if now < self.key_look_until and self.key_look_point:
            px, py = self.key_look_point
        elif self.mouse_follow():
            try:
                px = self.canvas.winfo_pointerx() - self.canvas.winfo_rootx()
                py = self.canvas.winfo_pointery() - self.canvas.winfo_rooty()
            except Exception:
                return (0.0, 0.0)
        else:
            return (0.0, 0.0)                 # çalarken düz bakar, sadece basılan tuşa döner
        dx, dy = px - self.cat_x, py - self.FACE_Y
        distance = math.hypot(dx, dy)
        if distance < 1:
            return (0.0, 0.0)
        strength = min(1.0, distance / 190)
        return (dx / distance * strength, dy / distance * strength)

    def _tick(self):
        if not self.alive:
            return
        now = time.perf_counter()
        dt = min(now - self.last_tick, 0.1)
        self.last_tick = now
        moving = False

        for side in ("left", "right"):
            if now > self.hold_until[side]:
                self.target[side] = list(self.rest[side])
            paw, target = self.paw[side], self.target[side]
            dx, dy = target[0] - paw[0], target[1] - paw[1]
            distance = math.hypot(dx, dy)
            if distance < 0.5:
                paw[0], paw[1] = target
            else:
                step = self.PAW_SPEED * dt
                if step >= distance:
                    paw[0], paw[1] = target
                else:
                    paw[0] += dx / distance * step
                    paw[1] += dy / distance * step
                moving = True
            if now <= self.hold_until[side]:
                moving = True

        if self.bounce < 0:
            self.bounce = min(0.0, self.bounce + 40.0 * dt)
            moving = True

        self.look_target = self._look_target(now)
        blend = min(1.0, 15 * dt)
        self.look_x += (self.look_target[0] - self.look_x) * blend
        self.look_y += (self.look_target[1] - self.look_y) * blend
        if abs(self.look_x - self.look_target[0]) > 0.01 or abs(self.look_y - self.look_target[1]) > 0.01:
            moving = True

        self._render_body()
        if moving:
            self._place_arms()
        try:
            self.canvas.after(self.FRAME_MS, self._tick)     # always running: the eyes follow the mouse
        except Exception:
            self.running = False

    # ---------- drawing ----------

    def _place_arms(self):
        canvas, style = self.canvas, self.style
        shoulder_y = style["shoulder_y"] + self.bounce * SCALE
        for side, sign in (("left", -1), ("right", 1)):
            parts = self.parts[side]
            shoulder_x = self.cat_x + sign * style["shoulder_dx"]
            paw_x, paw_y = self.paw[side]
            target = self.target[side]
            near = math.hypot(paw_x - target[0], paw_y - target[1])
            impact = max(0.0, 1.0 - near / (28 * SCALE))          # thincatarm.py gibi: hedefe yaklaşınca pati büyür
            radius = style["paw"] * (1 + style["grow"] * impact)
            canvas.coords(parts["back"], shoulder_x, shoulder_y, paw_x, paw_y)
            canvas.coords(parts["front"], shoulder_x, shoulder_y, paw_x, paw_y)
            canvas.coords(parts["paw"], paw_x - radius, paw_y - radius, paw_x + radius, paw_y + radius)
            pad_radius, pad_y = radius * 0.42, paw_y + radius * 0.17
            canvas.coords(parts["pad"], paw_x - pad_radius, pad_y - pad_radius,
                          paw_x + pad_radius, pad_y + pad_radius)
            bean_radius = max(radius * style["bean_r"], 1.5)
            for bean, (ox, oy) in zip(parts["beans"], style["bean_offsets"]):
                bx, by = paw_x + ox * radius, paw_y + oy * radius
                canvas.coords(bean, bx - bean_radius, by - bean_radius, bx + bean_radius, by + bean_radius)

    def _render_body(self):
        state = (round(self.bounce), round(self.look_x * 8), round(self.look_y * 8))
        if state == self.rendered_state:         # nothing visible changed: skip the expensive part
            return
        self.rendered_state = state
        self.surface.fill(self.clear_color)
        self._draw_cat(self.surface)
        raw = pygame.image.tostring(self.surface, "RGBA")
        image = Image.frombytes("RGBA", (DESIGN_W, DESIGN_H), raw)
        image = image.resize((self.WIDTH, self.HEIGHT), Image.Resampling.LANCZOS)
        self.photo = ImageTk.PhotoImage(image)   # keep the reference
        self.canvas.itemconfigure(self.image_item, image=self.photo)

    def _draw_cat(self, screen):
        cx = CAT_DX
        y = int(CAT_DY + self.bounce)
        look_x, look_y = self.look_x, self.look_y
        face_ox = int(look_x * 10)
        face_oy = round(look_y * 5.75) + 3
        ear_ox = int(-look_x * 5)
        ear_oy = round(-look_y * 3.45)
        pupil_ox = int(look_x * 4)
        pupil_oy = round(look_y * 3.45) + 1

        left_ear = [(cx - 125 + ear_ox, y - 60 + ear_oy), (cx - 145 + ear_ox, y - 165 + ear_oy),
                    (cx - 45 + ear_ox, y - 115 + ear_oy)]
        right_ear = [(cx + 125 + ear_ox, y - 60 + ear_oy), (cx + 145 + ear_ox, y - 165 + ear_oy),
                     (cx + 45 + ear_ox, y - 115 + ear_oy)]
        for ear in (left_ear, right_ear):
            pygame.draw.polygon(screen, CAT_WHITE, ear)
            pygame.draw.polygon(screen, OUTLINE, ear, 5)
        left_inner = [(cx - 115 + ear_ox, y - 75 + ear_oy), (cx - 130 + ear_ox, y - 142 + ear_oy),
                      (cx - 62 + ear_ox, y - 108 + ear_oy)]
        right_inner = [(cx + 115 + ear_ox, y - 75 + ear_oy), (cx + 130 + ear_ox, y - 142 + ear_oy),
                       (cx + 62 + ear_ox, y - 108 + ear_oy)]
        pygame.draw.polygon(screen, EAR_PINK, left_inner)
        pygame.draw.polygon(screen, EAR_PINK, right_inner)

        body = pygame.Rect(cx - 155, y - 125, 310, 260)
        pygame.draw.ellipse(screen, CAT_WHITE, body)
        pygame.draw.ellipse(screen, OUTLINE, body, 5)

        for offset in (-8, 8):
            end_dy = int(offset * 2.5) + round(look_y * 2.3)        # uçlar dışa doğru açılır
            pygame.draw.line(screen, OUTLINE, (cx - 135 + face_ox, y - 10 + offset + face_oy),
                             (cx - 175 + face_ox, y - 10 + face_oy + end_dy), 4)
            pygame.draw.line(screen, OUTLINE, (cx + 135 + face_ox, y - 10 + offset + face_oy),
                             (cx + 175 + face_ox, y - 10 + face_oy + end_dy), 4)

        pygame.draw.ellipse(screen, CHEEK_PINK, (cx - 105 + face_ox, y - 12 + face_oy, 36, 20))
        pygame.draw.ellipse(screen, CHEEK_PINK, (cx + 69 + face_ox, y - 12 + face_oy, 36, 20))

        for eye_center in (cx - 60, cx + 60):
            eye_x, eye_y = eye_center + face_ox, y - 35 + face_oy
            pygame.draw.circle(screen, OUTLINE, (eye_x, eye_y), 15)
            pupil_x, pupil_y = eye_x + pupil_ox, eye_y + pupil_oy
            pygame.draw.circle(screen, (40, 40, 55), (pupil_x, pupil_y), 10)
            pygame.draw.circle(screen, (255, 255, 255), (pupil_x - 3, pupil_y - 4), 4)
            pygame.draw.circle(screen, (255, 255, 255), (pupil_x + 3, pupil_y + 2), 2)

        pygame.draw.polygon(screen, EAR_PINK, [(cx - 7 + face_ox, y - 18 + face_oy),
                                               (cx + 7 + face_ox, y - 18 + face_oy),
                                               (cx + face_ox, y - 11 + face_oy)])
        pygame.draw.arc(screen, OUTLINE, (cx - 18 + face_ox, y - 15 + face_oy, 18, 16), math.pi, 2 * math.pi, 4)
        pygame.draw.arc(screen, OUTLINE, (cx + face_ox, y - 15 + face_oy, 18, 16), math.pi, 2 * math.pi, 4)