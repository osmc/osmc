"""Archery: point the Gear VR controller to aim, hold the trigger to draw, release to shoot.

Also works with a mouse, or arrow keys + Enter. 10 arrows per round.
Back or Home quits to Kodi.
"""
import math, os, random
import pygame

AIRMOUSE = "/run/gearvr-osmc/airmouse"
HISCORE = os.path.expanduser("~/.archery-hiscore")
ARROWS = 10
QUIT_KEYS = {getattr(pygame, k) for k in ("K_ESCAPE", "K_BACKSPACE", "K_AC_BACK", "K_AC_HOME") if hasattr(pygame, k)}
QUIT_KEYS.add(pygame.key.key_code("AC Home"))
SHOOT_KEYS = {pygame.K_RETURN, pygame.K_SPACE, pygame.K_KP_ENTER}
SKY, GRASS, WHITE, BLACK = (120, 180, 235), (70, 140, 60), (250, 250, 250), (20, 20, 20)
RINGS = [(WHITE, 10), (BLACK, 8), ((40, 110, 220), 6), ((220, 40, 40), 4), ((250, 210, 40), 2)]


def main():
    try:
        open(AIRMOUSE, "w").close()
    except OSError:
        pass
    pygame.init()
    screen = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
    w, h = screen.get_size()
    pygame.mouse.set_visible(False)
    pygame.event.set_grab(True)
    font = pygame.font.Font(None, h // 14)
    small = pygame.font.Font(None, h // 24)
    clock = pygame.time.Clock()
    try:
        best = int(open(HISCORE).read())
    except (OSError, ValueError):
        best = 0

    def new_round():
        return {"score": 0, "left": ARROWS, "hits": [], "wind": random.uniform(-1, 1)}

    game = new_round()
    aim = [w / 2, h / 2]
    radius = h / 7
    tx, ty, t = w / 2, h * 0.45, 0.0
    drawing, power, flight, message = False, 0.0, None, ""
    running = True
    while running:
        dt = clock.tick(60) / 1000
        t += dt
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT or (ev.type == pygame.KEYDOWN and ev.key in QUIT_KEYS):
                running = False
            elif ev.type == pygame.MOUSEMOTION:
                aim[0] += ev.rel[0]
                aim[1] += ev.rel[1]
            elif (ev.type == pygame.MOUSEBUTTONDOWN or (ev.type == pygame.KEYDOWN and ev.key in SHOOT_KEYS)) and not flight:
                if game["left"] == 0:
                    game, message = new_round(), ""
                else:
                    drawing, power = True, 0.0
            elif (ev.type == pygame.MOUSEBUTTONUP or (ev.type == pygame.KEYUP and ev.key in SHOOT_KEYS)) and drawing:
                drawing = False
                # weak draw drops low, wind pushes sideways; full draw takes ~1.2 s
                drop = (1 - power) * radius * 1.6
                drift = game["wind"] * radius * 0.35 * (1.3 - power)
                flight = {"x": aim[0] + drift + random.gauss(0, radius * 0.04),
                          "y": aim[1] + drop + random.gauss(0, radius * 0.04), "t": 0.0}
        keys = pygame.key.get_pressed()
        step = h * 0.6 * dt
        aim[0] += (keys[pygame.K_RIGHT] - keys[pygame.K_LEFT]) * step
        aim[1] += (keys[pygame.K_DOWN] - keys[pygame.K_UP]) * step
        aim[0], aim[1] = min(max(aim[0], 0), w), min(max(aim[1], 0), h)
        if drawing:
            power = min(1.0, power + dt / 1.2)
        # target sways more as the round goes on
        level = ARROWS - game["left"]
        cx = tx + math.sin(t * (0.5 + level * 0.08)) * w * (0.05 + level * 0.025)
        cy = ty + math.sin(t * 0.7) * h * 0.03

        if flight:
            flight["t"] += dt
            if flight["t"] >= 0.35:
                dist = math.hypot(flight["x"] - cx, flight["y"] - cy) / radius
                pts = max(0, 10 - int(dist * 10)) if dist < 1 else 0
                game["score"] += pts
                game["left"] -= 1
                if pts:
                    game["hits"].append((flight["x"] - cx, flight["y"] - cy))
                message = "%d!" % pts if pts else "Miss"
                if game["left"] == 0:
                    if game["score"] > best:
                        best = game["score"]
                        open(HISCORE, "w").write(str(best))
                        message = "New best: %d! Trigger to play again" % best
                    else:
                        message = "Score %d. Trigger to play again" % game["score"]
                flight = None
                game["wind"] = random.uniform(-1, 1)

        screen.fill(SKY)
        pygame.draw.rect(screen, GRASS, (0, h * 0.62, w, h * 0.38))
        pygame.draw.rect(screen, (110, 80, 50), (cx - radius * 0.08, cy, radius * 0.16, h * 0.62 - cy + radius))
        for color, r in RINGS:
            pygame.draw.circle(screen, color, (int(cx), int(cy)), int(radius * r / 10))
        for hx, hy in game["hits"]:
            pygame.draw.circle(screen, (90, 50, 20), (int(cx + hx), int(cy + hy)), max(3, h // 150))
        if flight:
            k = flight["t"] / 0.35
            ax, ay = w / 2 + (flight["x"] - w / 2) * k, h + (flight["y"] - h) * k
            pygame.draw.line(screen, (90, 50, 20), (ax, ay), (ax, ay + h * 0.08 * (1 - k)), max(2, h // 200))
        cr = h // 30
        pygame.draw.circle(screen, (255, 255, 255), (int(aim[0]), int(aim[1])), cr, 2)
        pygame.draw.line(screen, (255, 255, 255), (aim[0] - cr * 1.5, aim[1]), (aim[0] + cr * 1.5, aim[1]), 2)
        pygame.draw.line(screen, (255, 255, 255), (aim[0], aim[1] - cr * 1.5), (aim[0], aim[1] + cr * 1.5), 2)
        if drawing:
            pygame.draw.rect(screen, BLACK, (w * 0.3, h * 0.92, w * 0.4, h * 0.03), 2)
            pygame.draw.rect(screen, (240, 120, 30), (w * 0.3, h * 0.92, w * 0.4 * power, h * 0.03))
        wind = game["wind"]
        hud = "Score %d   Arrows %d   Best %d   Wind %s %.1f" % (
            game["score"], game["left"], best, ">" if wind > 0 else "<", abs(wind) * 10)
        screen.blit(small.render(hud, True, BLACK), (w * 0.03, h * 0.03))
        if message:
            img = font.render(message, True, BLACK)
            screen.blit(img, ((w - img.get_width()) / 2, h * 0.75))
        if not game["hits"] and game["left"] == ARROWS and not drawing:
            tip = "Point to aim. Hold trigger to draw, release to shoot. Back quits."
            img = small.render(tip, True, BLACK)
            screen.blit(img, ((w - img.get_width()) / 2, h * 0.85))
        pygame.display.flip()

    pygame.quit()
    try:
        os.remove(AIRMOUSE)
    except OSError:
        pass


if __name__ == "__main__":
    main()
