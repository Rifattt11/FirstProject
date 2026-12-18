import os
import random
import select
import shutil
import sys
import time
from abc import ABC, abstractmethod

if os.name == "nt":
    import msvcrt
else:
    import termios
    import tty


LEVELS = [(15, 9, 3), (19, 11, 4), (23, 13, 6), (29, 15, 8), (35, 17, 10), (41, 19, 12)]  # ширина, высота, монеты
SPEED_MAPS = [("Маленькая", 21, 11), ("Средняя", 31, 15), ("Большая", 41, 19)]

WALL = "#"
FLOOR = " "
COIN = "$"
KEY = "K"
EXIT = "E"
DIRECTIONS = [(0, -1), (0, 1), (-1, 0), (1, 0)]

ACTIONS = {
    "up": ("Вверх", ["UP", "w"]),
    "down": ("Вниз", ["DOWN", "s"]),
    "left": ("Влево", ["LEFT", "a"]),
    "right": ("Вправо", ["RIGHT", "d"]),
    "new_map": ("Новая карта", ["r"]),
    "pause": ("Пауза/назад", ["ESC", "p"]),
    "confirm": ("Выбрать", ["ENTER", "SPACE"]),
}
MOVES = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0)}

RESET = "\033[0m"
RED = "\033[31m"
BLUE = "\033[34m"
GREEN = "\033[92m"
YELLOW = "\033[93m"
CYAN = "\033[96m"
MAGENTA = "\033[95m"


def paint(text, color):
    return color + text + RESET


def visible_length(text):
    length = 0
    in_code = False
    for ch in text:
        if ch == "\033":
            in_code = True
        elif in_code:
            if ch == "m":
                in_code = False
        else:
            length += 1
    return length


SYMBOLS = {WALL: paint("██", BLUE), FLOOR: "  ", COIN: paint("♦ ", YELLOW), KEY: paint("♀ ", CYAN)}
PLAYER = paint("☺ ", MAGENTA)
EXIT_OPEN = paint("▒▒", GREEN)
EXIT_LOCKED = paint("▒▒", RED)
LEGEND = PLAYER + "ты   " + SYMBOLS[COIN] + "монета   " + SYMBOLS[KEY] + "ключ   " + EXIT_LOCKED + " дверь"


def frame(lines, title):
    title = " " + title + " "
    width = len(title)
    for line in lines:
        width = max(width, visible_length(line))
    result = [paint("╔" + title.center(width + 2, "═") + "╗", CYAN)]
    for line in lines:
        result.append(paint("║ ", CYAN) + line + " " * (width - visible_length(line)) + paint(" ║", CYAN))
    result.append(paint("╚" + "═" * (width + 2) + "╝", CYAN))
    return result


def format_time(seconds):
    return f"{int(seconds) // 60:02d}:{int(seconds) % 60:02d}.{int(seconds * 10) % 10}"


RUSSIAN = "йцукенгшщзхъфывапролджэячсмитьбю"  # чтобы wasd работало на русской раскладке
ENGLISH = "qwertyuiop[]asdfghjkl;'zxcvbnm,."
SPECIAL_KEYS = {"\r": "ENTER", "\n": "ENTER", " ": "SPACE", "\x1b": "ESC"}
KEY_NAMES = {"UP": "↑", "DOWN": "↓", "LEFT": "←", "RIGHT": "→", "ENTER": "Enter", "ESC": "Esc", "SPACE": "Пробел"}


def char_to_key(ch):
    if ch == "\x03":
        raise KeyboardInterrupt
    if ch in SPECIAL_KEYS:
        return SPECIAL_KEYS[ch]
    ch = ch.lower()
    if ch in RUSSIAN:
        return ENGLISH[RUSSIAN.index(ch)]
    return ch


def key_name(key):
    return KEY_NAMES.get(key, key.upper())


class KeyReader(ABC):
    def start(self):
        pass

    def stop(self):
        pass

    @abstractmethod
    def read_key(self, timeout=None):
        pass


class MacKeyReader(KeyReader):
    ARROWS = {"A": "UP", "B": "DOWN", "C": "RIGHT", "D": "LEFT"}

    def start(self):
        self.old_settings = termios.tcgetattr(sys.stdin)
        tty.setcbreak(sys.stdin)  # чтобы не надо было жать enter

    def stop(self):
        termios.tcsetattr(sys.stdin, termios.TCSADRAIN, self.old_settings)

    def read_key(self, timeout=None):
        if not select.select([sys.stdin], [], [], timeout)[0]:
            return None
        text = os.read(sys.stdin.fileno(), 3).decode("utf-8", errors="ignore")
        if len(text) == 3 and text.startswith("\x1b["):
            return self.ARROWS.get(text[2])
        if text == "":
            return None
        return char_to_key(text[0])


class WindowsKeyReader(KeyReader):
    ARROWS = {"H": "UP", "P": "DOWN", "K": "LEFT", "M": "RIGHT"}

    def read_key(self, timeout=None):
        end_time = time.time() + (timeout or 0)
        while timeout is not None and not msvcrt.kbhit():
            if time.time() > end_time:
                return None
            time.sleep(0.01)
        ch = msvcrt.getwch()
        if ch in "\x00\xe0":
            return self.ARROWS.get(msvcrt.getwch())
        return char_to_key(ch)


class Controls:
    def __init__(self):
        self.reset()

    def reset(self):
        self.keys = {}
        for action in ACTIONS:
            self.keys[action] = list(ACTIONS[action][1])

    def find_action(self, key):
        for action in self.keys:
            if key in self.keys[action]:
                return action
        return None

    def describe(self, action):
        names = []
        for key in self.keys[action]:
            names.append(key_name(key))
        return paint("/".join(names), CYAN)

    def change_key(self, action, new_key):
        old_owner = self.find_action(new_key)
        if old_owner is not None and old_owner != action:
            self.keys[old_owner].remove(new_key)
            if len(self.keys[old_owner]) == 0:
                self.keys[old_owner] = self.keys[action]
        self.keys[action] = [new_key]


class Screen:
    def start(self):
        if os.name == "nt":
            os.system("")
        print("\033[?25l\033[2J", end="")

    def stop(self):
        print(RESET + "\033[?25h\033[2J\033[H", end="")

    def clear(self):
        print("\033[2J", end="")

    def show(self, lines):
        columns, rows = shutil.get_terminal_size()
        width = 0
        for line in lines:
            width = max(width, visible_length(line) + 1)
        if width > columns or len(lines) > rows:
            lines = ["Окно терминала слишком маленькое",
                     f"Нужно {width}x{len(lines)}, сейчас {columns}x{rows}",
                     "Растяни окно"]
        text = "\033[H"
        for i in range(len(lines)):
            text += lines[i] + RESET + "\033[K"
            if i < len(lines) - 1:
                text += "\n"
        print(text + "\033[J", end="", flush=True)


class Menu:
    def __init__(self, reader, controls, screen):
        self.reader = reader
        self.controls = controls
        self.screen = screen

    def select(self, title, options, info=None, selected=0):
        self.screen.clear()
        while True:
            body = []
            if info:
                body = info + [""]
            for i in range(len(options)):
                if i == selected:
                    body.append(paint(f"► {i + 1}. {options[i]}", YELLOW))
                else:
                    body.append(f"  {i + 1}. {options[i]}")
            c = self.controls
            hints = [f"{c.describe('up')} {c.describe('down')} - выбор    {c.describe('confirm')} - ок",
                     f"{c.describe('pause')} - назад    1-9 - быстрый выбор"]
            self.screen.show(frame(body, title) + [""] + hints)

            key = self.reader.read_key()
            action = self.controls.find_action(key)
            if action == "up":
                selected = (selected - 1) % len(options)
            elif action == "down":
                selected = (selected + 1) % len(options)
            elif action == "confirm":
                return selected
            elif action == "pause":
                return None
            elif key and key.isdigit() and 1 <= int(key) <= len(options):
                return int(key) - 1


class Maze:
    def __init__(self, width, height):
        self.width = width
        self.height = height
        self.grid = [[WALL] * width for y in range(height)]
        self.total_coins = 0

    def is_walkable(self, x, y):
        return 0 <= x < self.width and 0 <= y < self.height and self.grid[y][x] != WALL


class MazeGenerator:
    def create(self, width, height, coins=0, with_key=False):
        maze = Maze(width, height)
        self.dig_passages(maze)
        self.place_items(maze, coins, with_key)
        return maze

    def dig_passages(self, maze):
        maze.grid[1][1] = FLOOR
        stack = [(1, 1)]
        while stack:
            x, y = stack[-1]
            neighbours = []
            for dx, dy in DIRECTIONS:
                nx, ny = x + dx * 2, y + dy * 2
                if 0 < nx < maze.width - 1 and 0 < ny < maze.height - 1 and maze.grid[ny][nx] == WALL:
                    neighbours.append((nx, ny))
            if not neighbours:
                stack.pop()
                continue
            nx, ny = random.choice(neighbours)
            maze.grid[(y + ny) // 2][(x + nx) // 2] = FLOOR
            maze.grid[ny][nx] = FLOOR
            stack.append((nx, ny))

    def count_steps(self, maze):
        steps = {(1, 1): 0}
        queue = [(1, 1)]
        while queue:
            x, y = queue.pop(0)
            for dx, dy in DIRECTIONS:
                if maze.is_walkable(x + dx, y + dy) and (x + dx, y + dy) not in steps:
                    steps[(x + dx, y + dy)] = steps[(x, y)] + 1
                    queue.append((x + dx, y + dy))
        return steps

    def place_items(self, maze, coins, with_key):
        steps = self.count_steps(maze)
        farthest = (1, 1)
        for cell in steps:
            if steps[cell] > steps[farthest]:
                farthest = cell
        maze.grid[farthest[1]][farthest[0]] = EXIT

        free = []
        for cell in steps:
            if cell != (1, 1) and cell != farthest:
                free.append(cell)
        random.shuffle(free)
        if with_key:
            for cell in free:
                if steps[cell] >= steps[farthest] // 2:  # ключ подальше от старта
                    free.remove(cell)
                    maze.grid[cell[1]][cell[0]] = KEY
                    break
        for x, y in free[:coins]:
            maze.grid[y][x] = COIN
        maze.total_coins = min(coins, len(free))


class Player:
    def __init__(self):
        self.x = 1
        self.y = 1
        self.coins = 0
        self.has_key = False
        self.steps = 0

    def move_to(self, x, y):
        self.x = x
        self.y = y
        self.steps += 1


class Progress:
    def __init__(self):
        self.opened_levels = 1
        self.completed_levels = 0
        self.coins = 0
        self.steps = 0
        self.best_times = {}

    def save_level(self, number, player):
        self.completed_levels += 1
        self.coins += player.coins
        self.steps += player.steps
        self.opened_levels = max(self.opened_levels, number + 1)

    def save_speed_run(self, map_name, seconds, player):
        self.steps += player.steps
        if map_name not in self.best_times or seconds < self.best_times[map_name]:
            self.best_times[map_name] = seconds
            return True
        return False

    def best_time_text(self, map_name):
        if map_name in self.best_times:
            return format_time(self.best_times[map_name])
        return "-"


class GameMode(ABC):
    next_button = ""

    def __init__(self, generator, progress):
        self.generator = generator
        self.progress = progress
        self.title = ""

    @abstractmethod
    def new_maze(self):
        pass

    @abstractmethod
    def status(self, maze, player):
        pass

    @abstractmethod
    def finish(self, maze, player):
        pass

    @abstractmethod
    def has_next(self):
        pass

    def is_exit_open(self, maze, player):
        return True

    def locked_message(self, maze, player):
        return ""

    def on_step(self, maze, player):
        return ""

    def pause(self):
        pass

    def resume(self):
        pass


class LevelsMode(GameMode):
    next_button = "Следующий уровень"

    def __init__(self, generator, progress, number):
        super().__init__(generator, progress)
        self.number = number

    def new_maze(self):
        width, height, coins = LEVELS[self.number - 1]
        self.title = f"Уровень {self.number}/{len(LEVELS)}"
        return self.generator.create(width, height, coins, with_key=True)

    def status(self, maze, player):
        key = "есть" if player.has_key else "нет"
        return f"Монеты: {player.coins}/{maze.total_coins} │ Ключ: {key} │ Шаги: {player.steps}"

    def is_exit_open(self, maze, player):
        return player.has_key and player.coins == maze.total_coins

    def locked_message(self, maze, player):
        need = []
        if player.coins < maze.total_coins:
            need.append(f"собери монеты (осталось {maze.total_coins - player.coins})")
        if not player.has_key:
            need.append("найди ключ")
        return "Дверь закрыта: " + " и ".join(need)

    def on_step(self, maze, player):
        cell = maze.grid[player.y][player.x]
        if cell == COIN:
            player.coins += 1
            message = f"+1 монета, осталось {maze.total_coins - player.coins}"
        elif cell == KEY:
            player.has_key = True
            message = "Ключ найден"
        else:
            return ""
        maze.grid[player.y][player.x] = FLOOR
        if self.is_exit_open(maze, player):
            message += ". Дверь открыта!"
        return message

    def finish(self, maze, player):
        self.progress.save_level(self.number, player)
        lines = [f"Уровень {self.number} пройден", f"Монет: {player.coins}", f"Шагов: {player.steps}"]
        self.number += 1
        if not self.has_next():
            lines += ["", "Все уровни пройдены!"]
        return lines

    def has_next(self):
        return self.number <= len(LEVELS)


class SpeedRunMode(GameMode):
    next_button = "Новая карта"

    def __init__(self, generator, progress, map_index):
        super().__init__(generator, progress)
        self.map_name, self.width, self.height = SPEED_MAPS[map_index]
        self.start_time = None
        self.pause_time = 0

    def new_maze(self):
        self.start_time = None  # таймер пойдет после первого шага
        self.title = f"На скорость ({self.map_name})"
        return self.generator.create(self.width, self.height)

    def seconds(self):
        if self.start_time is None:
            return 0.0
        return time.time() - self.start_time

    def on_step(self, maze, player):
        if self.start_time is None:
            self.start_time = time.time()
        return ""

    def pause(self):
        self.pause_time = time.time()

    def resume(self):
        if self.start_time is not None:
            self.start_time += time.time() - self.pause_time

    def status(self, maze, player):
        best = self.progress.best_time_text(self.map_name)
        return f"Время: {format_time(self.seconds())} │ Рекорд: {best} │ Шаги: {player.steps}"

    def finish(self, maze, player):
        seconds = self.seconds()
        lines = [f"Время: {format_time(seconds)}", f"Шагов: {player.steps}"]
        if self.progress.save_speed_run(self.map_name, seconds, player):
            lines.append("Новый рекорд!")
        return lines

    def has_next(self):
        return True


class Game:
    def __init__(self, reader, controls, screen, menu):
        self.reader = reader
        self.controls = controls
        self.screen = screen
        self.menu = menu

    def play(self, mode):
        while True:
            maze = mode.new_maze()
            player = Player()
            result = self.play_level(mode, maze, player)
            if result == "quit":
                return
            if result == "restart":
                continue
            options = ["В главное меню"]
            if mode.has_next():
                options.insert(0, mode.next_button)
            choice = self.menu.select("ПОБЕДА", options, mode.finish(maze, player))
            if not mode.has_next() or choice != 0:
                return

    def play_level(self, mode, maze, player):
        message = ""
        self.screen.clear()
        while True:
            self.screen.show(self.draw(mode, maze, player, message))
            action = self.controls.find_action(self.reader.read_key(0.1))
            if action in MOVES:
                message = self.try_move(mode, maze, player, MOVES[action])
                if maze.grid[player.y][player.x] == EXIT:
                    return "won"
            elif action == "new_map":
                return "restart"
            elif action == "pause":
                mode.pause()
                choice = self.menu.select("ПАУЗА", ["Продолжить", "Новая карта", "Выйти в меню"])
                mode.resume()
                if choice == 1:
                    return "restart"
                if choice == 2:
                    return "quit"
                self.screen.clear()

    def try_move(self, mode, maze, player, move):
        x = player.x + move[0]
        y = player.y + move[1]
        if not maze.is_walkable(x, y):
            return ""
        if maze.grid[y][x] == EXIT and not mode.is_exit_open(maze, player):
            return mode.locked_message(maze, player)
        player.move_to(x, y)
        return mode.on_step(maze, player)

    def draw(self, mode, maze, player, message):
        lines = frame([mode.status(maze, player)], mode.title)
        for y in range(maze.height):
            line = ""
            for x in range(maze.width):
                if x == player.x and y == player.y:
                    line += PLAYER
                elif maze.grid[y][x] == EXIT:
                    line += EXIT_OPEN if mode.is_exit_open(maze, player) else EXIT_LOCKED
                else:
                    line += SYMBOLS[maze.grid[y][x]]
            lines.append(line)
        c = self.controls
        lines += ["", LEGEND,
                  f"{c.describe('up')} {c.describe('down')} {c.describe('left')} {c.describe('right')} - ходить",
                  f"{c.describe('new_map')} - новая карта    {c.describe('pause')} - пауза"]
        if message:
            lines.append(paint(message, YELLOW))
        return lines


class App:
    def __init__(self, reader, screen):
        self.reader = reader
        self.screen = screen
        self.controls = Controls()
        self.menu = Menu(reader, self.controls, screen)
        self.game = Game(reader, self.controls, screen, self.menu)
        self.generator = MazeGenerator()
        self.progress = Progress()

    def run(self):
        selected = 0
        while True:
            choice = self.menu.select("ЛАБИРИНТ", ["Уровни", "На скорость", "Прогресс", "Управление", "Выход"],
                                      None, selected)
            if choice is not None:
                selected = choice
            if choice == 0:
                self.choose_level()
            elif choice == 1:
                self.choose_speed_map()
            elif choice == 2:
                self.show_progress()
            elif choice == 3:
                self.change_controls()
            elif choice == 4:
                return

    def choose_level(self):
        opened = min(self.progress.opened_levels, len(LEVELS))
        options = []
        for number in range(1, opened + 1):
            if number < self.progress.opened_levels:
                options.append(f"Уровень {number}  √")
            else:
                options.append(f"Уровень {number}")
        info = [f"Открыто уровней: {opened}/{len(LEVELS)}",
                "Чтобы открыть дверь, собери все " + SYMBOLS[COIN] + "и найди " + SYMBOLS[KEY]]
        choice = self.menu.select("УРОВНИ", options, info, opened - 1)
        if choice is not None:
            self.game.play(LevelsMode(self.generator, self.progress, choice + 1))

    def choose_speed_map(self):
        options = []
        for name, width, height in SPEED_MAPS:
            options.append(f"{name.ljust(10)} {width}x{height}   рекорд: {self.progress.best_time_text(name)}")
        choice = self.menu.select("НА СКОРОСТЬ", options, ["Таймер начнется с первого шага"])
        if choice is not None:
            self.game.play(SpeedRunMode(self.generator, self.progress, choice))

    def show_progress(self):
        p = self.progress
        lines = [f"Открыто уровней:  {min(p.opened_levels, len(LEVELS))}/{len(LEVELS)}",
                 f"Пройдено уровней: {p.completed_levels}",
                 f"Собрано монет:    {p.coins}",
                 f"Всего шагов:      {p.steps}",
                 "",
                 "Рекорды на скорость:"]
        for name, width, height in SPEED_MAPS:
            lines.append(f"  {name.ljust(10)} {p.best_time_text(name)}")
        self.menu.select("ПРОГРЕСС", ["Назад"], lines)

    def change_controls(self):
        selected = 0
        message = ""
        actions = list(ACTIONS)
        while True:
            options = []
            for action in actions:
                options.append(ACTIONS[action][0].ljust(13) + " " + self.controls.describe(action))
            options += ["Сбросить", "Назад"]
            choice = self.menu.select("УПРАВЛЕНИЕ", options, ["Выбери действие и нажми новую клавишу",
                                                              paint(message, GREEN)], selected)
            if choice is None or choice == len(options) - 1:
                return
            selected = choice
            if choice == len(actions):
                self.controls.reset()
                message = "Сброшено"
                continue
            name = ACTIONS[actions[choice]][0]
            self.screen.clear()
            self.screen.show(frame([f"Нажми новую клавишу для: {name}"], "УПРАВЛЕНИЕ"))
            key = None
            while key is None:
                key = self.reader.read_key()
            self.controls.change_key(actions[choice], key)
            message = f"{name}: {key_name(key)}"


def main():
    if not sys.stdin.isatty():
        print("Запускать через терминал: python3 main.py")
        return
    if os.name == "nt":
        reader = WindowsKeyReader()
    else:
        reader = MacKeyReader()
    screen = Screen()
    reader.start()
    screen.start()
    try:
        App(reader, screen).run()
    except KeyboardInterrupt:
        pass
    finally:
        screen.stop()
        reader.stop()


if __name__ == "__main__":
    main()