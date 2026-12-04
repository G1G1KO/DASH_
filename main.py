import math
import random
from pathlib import Path

import pygame


WIDTH = 1000
HEIGHT = 625
HALF_WIDTH = WIDTH // 2
ROAD_WIDTH = 1800
SEGMENT_LENGTH = 200
CAMERA_DEPTH = 0.2
CAMERA_HEIGHT = 1500
DRAW_DISTANCE = 200
MAP_LENGTH = 8000
POSITION_SCALE = 60

MAX_SPEED = 140
ACCEL = 28
BREAKING = -55
DECEL = -40
MAX_OFF_SPEED = 40
OFF_DECEL = -70
ENEMY_SPEED = 8
HIT_SPEED = 20

LANES = {"A": -2 / 3, "B": 0.0, "C": 2 / 3}
COLLISION_LANE_TOLERANCE = 0.36
BASE_DIR = Path(__file__).resolve().parent
IMAGE_DIR = BASE_DIR / "Dash" / "images"

COLOR = {
    "tar": ("#7f7f88", "#85858d"),
    "rumble": ("#a8a6ad", "#b4b1ba"),
    "grass": ("#c5b6a5", "#bdb0a2"),
}


def clamp(value, low, high):
    return max(low, min(high, value))


def pad(value, zeros=0):
    text = str(abs(int(value)))
    return "0" * max(0, zeros - len(text)) + text


def get_rand(low, high):
    return random.randint(low, high)


def format_lap_time(elapsed_ms):
    minutes = elapsed_ms // 60000
    seconds = (elapsed_ms // 1000) % 60
    milliseconds = elapsed_ms % 1000
    return f"{minutes}'{pad(seconds, 2)}\"{pad(milliseconds, 3)}"


class Line:
    def __init__(self, index):
        self.x = 0.0
        self.y = 0.0
        self.z = index * SEGMENT_LENGTH + 270
        self.screen_x = 0.0
        self.screen_y = 0.0
        self.screen_width = 0.0
        self.curve = 0.0

    def project(self, camera_x, camera_y, camera_z):
        scale = CAMERA_DEPTH / (self.z - camera_z)
        self.screen_x = (1 + scale * (self.x - camera_x)) * HALF_WIDTH
        self.screen_y = int((1 - scale * (self.y - camera_y)) * HEIGHT / 2)
        self.screen_width = scale * ROAD_WIDTH * HALF_WIDTH


class Car:
    def __init__(self, position, lane):
        self.start_position = float(position)
        self.start_lane = lane
        self.position = float(position)
        self.lane = lane


class Game:
    def __init__(self, pygame_module):
        pygame_module.init()
        pygame_module.display.set_caption("Dash")
        self.screen = pygame_module.display.set_mode((WIDTH, HEIGHT))
        self.clock = pygame_module.time.Clock()

        self.muted = False
        self.font = pygame_module.font.Font(None, 28)
        self.large_font = pygame_module.font.Font(None, 72)

        self.images = {}
        self.load_images(pygame_module)
        self.setup_audio(pygame_module)

        self.lines = [Line(i) for i in range(DRAW_DISTANCE)]
        lane_values = tuple(LANES.values())
        self.cars = [
            Car(group * 36 + lane_index * 12, lane)
            for group in range(8)
            for lane_index, lane in enumerate(lane_values)
        ]
        self.highscores = []
        self.map = self.generate_map()
        self.finish_score = self.map[-2]["to"]
        self.reset()

    def load_images(self, pygame_module):
        self.images["tree"] = pygame_module.image.load(
            str(IMAGE_DIR / "tree.png")
        ).convert_alpha()
        self.images["hero"] = pygame_module.image.load(
            str(IMAGE_DIR / "hero.png")
        ).convert_alpha()
        self.images["car"] = pygame_module.image.load(
            str(IMAGE_DIR / "car04.png")
        ).convert_alpha()
        self.images["finish"] = pygame_module.image.load(
            str(IMAGE_DIR / "finish.png")
        ).convert_alpha()
        self.images["sky"] = pygame_module.image.load(
            str(IMAGE_DIR / "cloud.jpg")
        ).convert()

    def setup_audio(self, pygame_module):
        try:
            pygame_module.mixer.init()
            self.sounds = {
                "beep": pygame_module.mixer.Sound(buffer=bytes([128] * 400)),
                "honk": pygame_module.mixer.Sound(buffer=bytes([128] * 600)),
            }
            self.make_tone("beep", 700, 0.08)
            self.make_tone("honk", 180, 0.16)
        except pygame_module.error:
            self.sounds = {}

    def make_tone(self, name, frequency, duration):
        if not hasattr(pygame, "sndarray"):
            return
        try:
            import numpy as np

            sample_rate = pygame.mixer.get_init()[0]
            frames = int(sample_rate * duration)
            samples = (32767 * 0.25 * np.sin(
                2 * np.pi * frequency * np.arange(frames) / sample_rate
            )).astype(np.int16)
            stereo = np.column_stack((samples, samples))
            self.sounds[name] = pygame.sndarray.make_sound(stereo)
        except (ImportError, AttributeError, pygame.error):
            pass

    def play_sound(self, name):
        if not self.muted and name in self.sounds:
            try:
                self.sounds[name].play()
            except pygame.error:
                pass

    def generate_map(self):
        map_sections = []
        i = 0
        while i < MAP_LENGTH:
            i += get_rand(0, 50)
            section = {"from": i, "to": i + get_rand(300, 600)}
            i = section["to"]
            rand_height = get_rand(-5, 5)
            rand_curve = get_rand(5, 30) * (1 if random.random() >= 0.5 else -1)
            rand_interval = get_rand(20, 40)

            chance = random.random()
            if chance > 0.9:
                section["curve"] = lambda _, value=rand_curve: value
                section["height"] = lambda _, value=rand_height: value
            elif chance > 0.8:
                section["curve"] = lambda _: 0
                section["height"] = lambda step, interval=rand_interval: math.sin(step / interval) * 1000
            elif chance > 0.7:
                section["curve"] = lambda _: 0
                section["height"] = lambda _, value=rand_height: value
            else:
                section["curve"] = lambda _, value=rand_curve: value
                section["height"] = lambda _: 0
            map_sections.append(section)

        map_sections.append({
            "from": i,
            "to": i + DRAW_DISTANCE,
            "curve": lambda _: 0,
            "height": lambda _: 0,
        })
        map_sections.append({"from": math.inf})
        return map_sections

    def reset(self):
        self.in_game = False

        self.start_time = pygame.time.get_ticks()
        self.player_x = 0.0
        self.world_distance = 0.0
        self.hero_frame = 1
        self.speed = 0.0
        self.score = 0.0
        self.position = 0.0
        self.cloud_offset = 0
        self.section_progress = 0.0
        self.map_index = 0
        self.elapsed_ms = 0
        self.time_text = "0"
        self.score_text = "0"
        self.lap_text = "0'00\"000"
        self.game_result = None
        self.finish_line_index = None

        for line in self.lines:
            line.curve = 0
            line.y = 0
        for car in self.cars:
            car.position = car.start_position
            car.lane = car.start_lane

    def start_countdown(self):
        if self.in_game:
            return
        self.game_result = None
        self.countdown_sequence = 3
        self.countdown_phase = "three"
        self.countdown_started = pygame.time.get_ticks()

    def begin_race(self):
        self.reset()
        self.in_game = True
        self.start_time = pygame.time.get_ticks()
        self.play_sound("beep")

    def update_countdown(self):
        if not hasattr(self, "countdown_phase"):
            return
        elapsed = pygame.time.get_ticks() - self.countdown_started
        step = elapsed // 1000
        if step == 0:
            self.countdown_phase = "three"
        elif step == 1:
            self.countdown_phase = "two"
        elif step == 2:
            self.countdown_phase = "one"
        else:
            del self.countdown_phase
            del self.countdown_sequence
            self.begin_race()

    def update(self, step):
        if hasattr(self, "countdown_phase"):
            self.update_countdown()
            return

        self.world_distance += self.speed * step * POSITION_SCALE
        self.position = self.world_distance % (
            DRAW_DISTANCE * SEGMENT_LENGTH
        )

        start_index = int(self.position // SEGMENT_LENGTH)
        end_index = (start_index + DRAW_DISTANCE - 1) % DRAW_DISTANCE
        self.score += self.speed * step

        self.player_x -= (self.lines[start_index].curve / 5000) * step * self.speed
        keys = pygame.key.get_pressed()
        if keys[pygame.K_RIGHT]:
            self.player_x += 0.024 * step * self.speed
            self.hero_frame = 2
        elif keys[pygame.K_LEFT]:
            self.player_x -= 0.024 * step * self.speed
            self.hero_frame = 0
        else:
            self.hero_frame = 1
        self.player_x = clamp(self.player_x, -3, 3)

        if self.in_game and keys[pygame.K_UP]:
            self.speed = clamp(self.speed + ACCEL * step, 0, MAX_SPEED)
        elif self.in_game and keys[pygame.K_DOWN]:
            self.speed = clamp(self.speed + BREAKING * step, 0, MAX_SPEED)
        elif self.in_game:
            self.speed = clamp(self.speed + DECEL * step, 0, MAX_SPEED)

        if abs(self.player_x) > 0.85 and self.speed >= MAX_OFF_SPEED:
            self.speed = clamp(self.speed + OFF_DECEL * step, 0, MAX_SPEED)

        if not self.in_game:
            self.speed = clamp(self.speed + BREAKING * step, 0, MAX_SPEED)

        if self.score >= self.finish_score:
            self.end_game(start_index)
            return

        remaining_to_finish = self.finish_score - self.score
        remaining_road_distance = remaining_to_finish * POSITION_SCALE
        if (
            0 <= remaining_road_distance
            < (DRAW_DISTANCE - 1) * SEGMENT_LENGTH
        ):
            self.finish_line_index = int(
                self.finish_score * POSITION_SCALE / SEGMENT_LENGTH
            ) % DRAW_DISTANCE
        else:
            self.finish_line_index = None

        current = self.map[self.map_index]
        in_section = current["from"] < self.score and current["to"] > self.score
        if in_section:
            self.section_progress += self.speed * step
        self.lines[end_index].curve = (
            current["curve"](self.section_progress) if in_section else 0
        )
        self.lines[end_index].y = (
            current["height"](self.section_progress) if in_section else 0
        )
        if current["to"] <= self.score:
            self.map_index += 1
            self.section_progress = 0

        if self.in_game:
            self.score_text = str(int(self.score)).zfill(8)
            self.elapsed_ms = pygame.time.get_ticks() - self.start_time
            self.time_text = str(self.elapsed_ms // 1000).zfill(3)
            self.lap_text = format_lap_time(self.elapsed_ms)

        player_segment = self.world_distance / SEGMENT_LENGTH
        for car in self.cars:
            car.position += ENEMY_SPEED * step
            if car.position < player_segment - 1:
                car.position = player_segment + DRAW_DISTANCE * 2

            if (
                abs(car.position - player_segment) < 1
                and abs(self.player_x - car.lane) < COLLISION_LANE_TOLERANCE
            ):
                self.speed = min(HIT_SPEED, self.speed)
                if self.in_game:
                    self.play_sound("honk")

        self.cloud_offset -= int(
            self.lines[start_index].curve * step * self.speed * 0.13
        )
        self.draw_road(start_index)

    def end_game(self, start_index):
        self.in_game = False
        self.game_result = "finish"
        self.speed = 0
        self.finish_line_index = (start_index + 1) % DRAW_DISTANCE
        self.elapsed_ms = pygame.time.get_ticks() - self.start_time
        self.time_text = str(self.elapsed_ms // 1000).zfill(3)
        self.score_text = str(int(self.score)).zfill(8)
        self.lap_text = format_lap_time(self.elapsed_ms)
        self.highscores.append(self.lap_text)
        self.highscores.sort()
        self.highscores = self.highscores[:12]
        self.draw_road(start_index)

    def draw_scaled_sprite(self, image, dest_x, dest_y, dest_width, dest_height):
        scaled = pygame.transform.smoothscale(
            image, (max(1, int(dest_width)), max(1, int(dest_height)))
        )
        self.screen.blit(scaled, (int(dest_x), int(dest_y)))

    def draw_outside_sprite(self, line, sprite, side):
        scale = 1.8
        dest_width = sprite.get_width() * line.screen_width / 265 * scale
        dest_height = sprite.get_height() * line.screen_width / 265 * scale
        road_edge = line.screen_x + side * line.screen_width * 1.15

        if side < 0:
            dest_x = road_edge - dest_width
        else:
            dest_x = road_edge

        dest_y = line.screen_y + 4 - dest_height
        self.draw_scaled_sprite(sprite, dest_x, dest_y, dest_width, dest_height)

    def draw_traffic_car(self, line, car):
        image = self.images["car"]
        scale = 1.4
        dest_width = image.get_width() * line.screen_width / 265 * scale
        dest_height = image.get_height() * line.screen_width / 265 * scale
        center_x = line.screen_x + line.screen_width * car.lane
        dest_x = center_x - dest_width / 2
        dest_y = line.screen_y + 4 - dest_height
        self.draw_scaled_sprite(image, dest_x, dest_y, dest_width, dest_height)

    def draw_finish_gate(self, line):
        image = self.images["finish"]
        dest_width = max(120, image.get_width() * line.screen_width / 265)
        dest_height = dest_width * image.get_height() / image.get_width()
        dest_x = line.screen_x - dest_width / 2
        dest_y = line.screen_y + 4 - dest_height
        self.draw_scaled_sprite(image, dest_x, dest_y, dest_width, dest_height)

    def draw_finish_line(self, previous, line):
        for row in range(2):
            row_top = row / 2
            row_bottom = (row + 1) / 2
            top_y = previous.screen_y + (line.screen_y - previous.screen_y) * row_top
            bottom_y = previous.screen_y + (line.screen_y - previous.screen_y) * row_bottom
            top_x = previous.screen_x + (line.screen_x - previous.screen_x) * row_top
            bottom_x = previous.screen_x + (line.screen_x - previous.screen_x) * row_bottom
            top_width = previous.screen_width + (
                line.screen_width - previous.screen_width
            ) * row_top
            bottom_width = previous.screen_width + (
                line.screen_width - previous.screen_width
            ) * row_bottom

            for tile in range(12):
                left = -1 + tile * (2 / 12)
                right = -1 + (tile + 1) * (2 / 12)
                color = (
                    (235, 235, 235)
                    if (tile + row) % 2 == 0
                    else (25, 25, 25)
                )
                pygame.draw.polygon(
                    self.screen,
                    color,
                    [
                        (int(top_x + top_width * left), int(top_y)),
                        (int(top_x + top_width * right), int(top_y)),
                        (int(bottom_x + bottom_width * right), int(bottom_y)),
                        (int(bottom_x + bottom_width * left), int(bottom_y)),
                    ],
                )

    def draw_road(self, start_index):
        horizon = int(HEIGHT * 0.53)
        self.screen.fill((48, 90, 145), (0, 0, WIDTH, horizon))
        pygame.draw.rect(
            self.screen,
            (74, 112, 156),
            (0, horizon - 18, WIDTH, 18),
        )
        pygame.draw.rect(
            self.screen,
            pygame.Color(COLOR["grass"][0]),
            (0, horizon, WIDTH, HEIGHT - horizon),
        )

        max_y = HEIGHT
        camera_x = self.player_x * ROAD_WIDTH
        camera_h = CAMERA_HEIGHT + self.lines[start_index].y
        x = 0.0
        dx = 0.0

        sections = []
        for n in range(start_index, start_index + DRAW_DISTANCE):
            line = self.lines[n % DRAW_DISTANCE]
            line.project(
                camera_x - x,
                camera_h,
                start_index * SEGMENT_LENGTH - (
                    DRAW_DISTANCE * SEGMENT_LENGTH if n >= DRAW_DISTANCE else 0
                ),
            )
            x += dx
            dx += line.curve

            if line.screen_y >= max_y:
                continue
            max_y = line.screen_y
            sections.append((n, line))

        for n, line in reversed(sections):
            previous_index = (n - 1) % DRAW_DISTANCE
            previous = self.lines[previous_index]

            even = (n // 2) % 2
            grass = pygame.Color(COLOR["grass"][even])
            rumble = pygame.Color(COLOR["rumble"][even])
            tar = pygame.Color(COLOR["tar"][even])

            pygame.draw.polygon(
                self.screen,
                grass,
                [
                    (WIDTH // 4 - (HALF_WIDTH + 2), previous.screen_y),
                    (WIDTH // 4 + (HALF_WIDTH + 2), previous.screen_y),
                    (WIDTH // 4 + HALF_WIDTH, line.screen_y),
                    (WIDTH // 4 - HALF_WIDTH, line.screen_y),
                ],
            )
            pygame.draw.polygon(
                self.screen,
                grass,
                [
                    ((WIDTH // 4) * 3 - (HALF_WIDTH + 2), previous.screen_y),
                    ((WIDTH // 4) * 3 + (HALF_WIDTH + 2), previous.screen_y),
                    ((WIDTH // 4) * 3 + HALF_WIDTH, line.screen_y),
                    ((WIDTH // 4) * 3 - HALF_WIDTH, line.screen_y),
                ],
            )
            pygame.draw.polygon(
                self.screen,
                rumble,
                [
                    (int(previous.screen_x - previous.screen_width * 1.15), previous.screen_y),
                    (int(previous.screen_x + previous.screen_width * 1.15), previous.screen_y),
                    (int(line.screen_x + line.screen_width * 1.15), line.screen_y),
                    (int(line.screen_x - line.screen_width * 1.15), line.screen_y),
                ],
            )
            pygame.draw.polygon(
                self.screen,
                tar,
                [
                    (int(previous.screen_x - previous.screen_width), previous.screen_y),
                    (int(previous.screen_x + previous.screen_width), previous.screen_y),
                    (int(line.screen_x + line.screen_width), line.screen_y),
                    (int(line.screen_x - line.screen_width), line.screen_y),
                ],
            )
            if (n // 2) % 2 == 0:
                for lane_mark in (-1 / 3, 1 / 3):
                    previous_mark_x = (
                        previous.screen_x + previous.screen_width * lane_mark
                    )
                    mark_x = line.screen_x + line.screen_width * lane_mark
                    mark_width = max(1.0, previous.screen_width * 0.004)
                    line_mark_width = max(1.0, line.screen_width * 0.004)
                    pygame.draw.polygon(
                        self.screen,
                        (190, 190, 195),
                        [
                            (int(previous_mark_x - mark_width), previous.screen_y),
                            (int(previous_mark_x + mark_width), previous.screen_y),
                            (int(mark_x + line_mark_width), line.screen_y),
                            (int(mark_x - line_mark_width), line.screen_y),
                        ],
                    )

            if n % 12 == 0:
                self.draw_outside_sprite(line, self.images["tree"], -1)
            if (n + 6) % 12 == 0:
                self.draw_outside_sprite(line, self.images["tree"], 1)

        player_segment = self.world_distance / SEGMENT_LENGTH
        for car in sorted(self.cars, key=lambda item: item.position, reverse=True):
            relative_position = car.position - player_segment
            if 0 <= relative_position < DRAW_DISTANCE:
                car_line_index = (
                    start_index + int(relative_position)
                ) % DRAW_DISTANCE
                self.draw_traffic_car(self.lines[car_line_index], car)

        if self.finish_line_index is not None:
            finish_line = self.lines[self.finish_line_index]
            finish_offset = (
                self.finish_line_index - start_index
            ) % DRAW_DISTANCE
            if finish_offset > 0:
                finish_previous = self.lines[
                    (self.finish_line_index - 1) % DRAW_DISTANCE
                ]
                self.draw_finish_line(finish_previous, finish_line)
            self.draw_finish_gate(finish_line)

        self.draw_hero()
        self.draw_hud()

    def draw_hero(self):
        frame = getattr(self, "hero_frame", 1)
        source_width = self.images["hero"].get_width() // 3
        source = pygame.Rect(
            frame * source_width, 0, source_width, self.images["hero"].get_height()
        )
        image = self.images["hero"].subsurface(source)
        image = pygame.transform.scale(image, (230, 118))
        self.screen.blit(image, (HALF_WIDTH - 115, HEIGHT - 148))

    def draw_text(self, text, x, y, color=(255, 255, 255), center=False):
        surface = self.font.render(text, True, color)
        rect = surface.get_rect()
        rect.topleft = (x, y)
        if center:
            rect.center = (x, y)
        self.screen.blit(surface, rect)

    def draw_hud(self):
        if not self.in_game:
            return
        pygame.draw.rect(self.screen, (34, 34, 34), (0, 0, WIDTH, 52))
        self.draw_text("TIME", 20, 12, (245, 114, 20))
        self.draw_text(self.time_text, 105, 12, (244, 244, 48))
        self.draw_text("SCORE", 310, 12, (166, 26, 157))
        self.draw_text(self.score_text, 405, 12)
        self.draw_text("LAP", 650, 12, (0, 130, 223))
        self.draw_text(self.lap_text, 705, 12)
        self.draw_text(f"{int(self.speed)} km/h", WIDTH - 20, HEIGHT - 38, (230, 46, 19), True)

    def draw_home(self):
        if self.in_game:
            return
        preview_start = int(self.position // SEGMENT_LENGTH) if hasattr(self, "position") else 0
        self.draw_road(preview_start)

        title = pygame.font.Font(None, 150).render("DASH", True, (225, 225, 225))
        title = title.subsurface(title.get_bounding_rect()).copy()
        rect = title.get_rect(center=(HALF_WIDTH, int(HEIGHT * 0.32)))
        self.screen.blit(title, rect)

        if self.game_result:
            center = pygame.font.Font(None, 86).render("FINISH!", True, (255, 230, 70))
            rect = center.get_rect(center=(HALF_WIDTH, int(HEIGHT * 0.52)))
            self.screen.blit(center, rect)
            prompt = pygame.font.Font(None, 36).render(
                "PRESS C TO RACE AGAIN", True, (235, 235, 235)
            )
            rect = prompt.get_rect(center=(HALF_WIDTH, int(HEIGHT * 0.63)))
            self.screen.blit(prompt, rect)
        elif hasattr(self, "countdown_phase"):
            text = {
                "three": "3",
                "two": "2",
                "one": "1",
            }[self.countdown_phase]
            center = self.large_font.render(text, True, (217, 187, 243))
        else:
            center = pygame.font.Font(None, 52).render("INSERT COIN", True, (215, 215, 215))
        rect = center.get_rect(center=(HALF_WIDTH, int(HEIGHT * 0.52)))
        self.screen.blit(center, rect)

        for i, lap in enumerate(self.highscores[:12]):
            column = i // 4
            row = i % 4
            self.draw_text(
                f"{i + 1:02}. {lap}",
                35 + column * 250,
                HEIGHT - 95 + row * 22,
                (158, 149, 168),
            )

    def handle_event(self, event):
        if event.type == pygame.QUIT:
            return False
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                self.reset()
            elif event.key == pygame.K_m:
                self.muted = not self.muted
            elif event.key == pygame.K_c:
                self.start_countdown()
        return True

    def run(self):
        running = True
        hero_frame = 1
        self.hero_frame = hero_frame
        while running:
            for event in pygame.event.get():
                running = self.handle_event(event)

            step = min(0.04, self.clock.tick(60) / 1000)
            if hasattr(self, "countdown_phase"):
                self.draw_home()
                self.update_countdown()
            elif self.in_game:
                self.update(step)
            else:
                self.draw_home()

            pygame.display.flip()

        pygame.quit()


if __name__ == "__main__":
    random.seed()
    game = Game(pygame)
    game.run()
