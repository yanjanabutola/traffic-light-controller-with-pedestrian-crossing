import threading
import time
from traffic_light import light_behavior
from pedestrian import pedestrian_logic
import shared_state

def main():
    lights = ['NORTH', 'SOUTH', 'EAST', 'WEST']
    green_light_duration = 10
    MIN_CAR_CYCLES_BEFORE_PED = 2
    
    print("Starting Interruptible Traffic Light Simulation")
    print(f"Each light will be green for up to {green_light_duration} seconds.")
    print("A valid pedestrian request will interrupt a green light.")
    print("Press Ctrl+C to stop the simulation.\n")
    
    # Start light threads
    for light_name in lights:
        thread = threading.Thread(target=light_behavior, args=(light_name,), name=f"{light_name}-Light-Thread")
        thread.daemon = True
        thread.start()

    # Start pedestrian thread
    pedestrian_thread = threading.Thread(target=pedestrian_logic, name="Pedestrian-Thread")
    pedestrian_thread.daemon = True
    pedestrian_thread.start()

    current_light_index = 0
    with shared_state.data_lock:
        shared_state.current_green_light = lights[current_light_index]
        shared_state.car_cycles_since_ped_crossing = MIN_CAR_CYCLES_BEFORE_PED

    try:
        while True:
            with shared_state.pedestrian_condition:
                was_notified = shared_state.pedestrian_condition.wait(timeout=green_light_duration)
                can_pedestrian_cross = False

                if was_notified:
                    with shared_state.data_lock:
                        if shared_state.car_cycles_since_ped_crossing >= MIN_CAR_CYCLES_BEFORE_PED:
                            can_pedestrian_cross = True
                
                if can_pedestrian_cross:
                    print("Green light interrupted for pedestrian.")
                    
                    with shared_state.data_lock:
                        shared_state.current_green_light = 'NONE'
                    time.sleep(2)

                    print("WALK sign is ON. Pedestrians can cross.")
                    time.sleep(8)
                    print("WALK sign is OFF.")

                    with shared_state.data_lock:
                        shared_state.pedestrian_wants_to_cross = False
                        shared_state.car_cycles_since_ped_crossing = 0
                else:
                    with shared_state.data_lock:
                        shared_state.car_cycles_since_ped_crossing += 1

            current_light_index = (current_light_index + 1) % len(lights)
            with shared_state.data_lock:
                shared_state.current_green_light = lights[current_light_index]

    except KeyboardInterrupt:
        print("\nSimulation stopped by user.")

if __name__ == "__main__":
    main()
