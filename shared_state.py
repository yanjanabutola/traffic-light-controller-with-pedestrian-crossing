import threading
data_lock = threading.Lock()
current_green_light = 'NONE'     
pedestrian_wants_to_cross = False
car_cycles_since_ped_crossing = 0
pedestrian_condition = threading.Condition()