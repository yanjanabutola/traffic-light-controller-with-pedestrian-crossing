import time
import random
import shared_state

def pedestrian_logic():
    while True:
        time_to_wait = random.randint(20, 30)
        time.sleep(time_to_wait)
        print("\nPedestrian has arrived and pressed the button.")
        with shared_state.pedestrian_condition:
            shared_state.pedestrian_wants_to_cross = True
            print("Signaling the main controller.")
            shared_state.pedestrian_condition.notify()
