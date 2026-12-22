import math
from array import array
import pygame

sounds, enabled = {}, True

def init():
    try:
        if not pygame.mixer.get_init():
            pygame.mixer.init(44100, -16, 1, 256)
        rate, _, channels = pygame.mixer.get_init()
        for name, notes in {"move": [(660, .03)], "select": [(660, .04), (990, .06)], "back": [(520, .04), (350, .06)]}.items():
            data = array("h")
            for freq, secs in notes:
                n = int(rate * secs)
                for i in range(n):
                    env = min(1, i / (rate * .004)) * (1 - i / n) ** 2
                    data.extend([int(5000 * env * math.sin(2 * math.pi * freq * i / rate))] * channels)
            sounds[name] = pygame.mixer.Sound(buffer=data.tobytes())
    except pygame.error as e:
        print("Sound unavailable:", e)

def play(name):
    if enabled and name in sounds:
        sounds[name].play()
