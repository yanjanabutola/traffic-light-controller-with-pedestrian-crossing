import time
import shared_state

def light_behavior(name):
    is_currently_green = False
    while True:
        with shared_state.data_lock:
            is_my_turn = shared_state.current_green_light == name

        if is_my_turn and not is_currently_green:
            print(f"Light {name} is now GREEN.")
            is_currently_green = True
        elif not is_my_turn:
            is_currently_green = False

        time.sleep(0.1)
