# traffic_gui.py
import threading
import time
import random
import tkinter as tk

import shared_state
from traffic_light import light_behavior
from pedestrian import pedestrian_logic

# ------------------------
# Configuration
# ------------------------
GREEN_TIME = 10
PEDESTRIAN_TIME = 10
CYCLES_BEFORE_PEDESTRIAN = 2
EMERGENCY_TIME = 6

# Strict order requested by user
LIGHT_ORDER = ["NORTH", "SOUTH", "EAST", "WEST"]

# Stop flag for threads
stop_event = threading.Event()

# Ensure shared_state helper fields exist
with shared_state.data_lock:
    if not hasattr(shared_state, "emergency_queue"):
        shared_state.emergency_queue = []
    if not hasattr(shared_state, "emergency_active"):
        shared_state.emergency_active = False
    if not hasattr(shared_state, "remaining_time"):
        shared_state.remaining_time = 0
    if not hasattr(shared_state, "car_cycles_since_ped_crossing"):
        shared_state.car_cycles_since_ped_crossing = 0

# ------------------------
# Controller logic
# ------------------------
def controller_logic():
    """
    Controller loop:
      - Cycle lights in order: NORTH -> SOUTH -> EAST -> WEST.
      - Each green lasts GREEN_TIME seconds.
      - After CYCLES_BEFORE_PEDESTRIAN completed greens, run pedestrian phase (PEDESTRIAN_TIME).
      - When an emergency is queued, it is serviced immediately after the current normal green finishes.
      - After emergency, resume the normal sequence based on the last completed normal direction
        (so order is preserved as if the emergency temporarily paused the cycle).
      - After an emergency completes, pedestrian counter resets and two greens must complete
        before pedestrian phase may occur again.
    """
    index = 0
    completed_green_count = 0
    last_normal_index = 0

    # initialize state
    with shared_state.data_lock:
        shared_state.current_green_light = LIGHT_ORDER[index]
        shared_state.pedestrian_wants_to_cross = False
        shared_state.emergency_active = False
        shared_state.remaining_time = GREEN_TIME
        shared_state.car_cycles_since_ped_crossing = 0

    while not stop_event.is_set():
        # Start normal green for current index
        with shared_state.data_lock:
            current_dir = LIGHT_ORDER[index]
            shared_state.current_green_light = current_dir
            shared_state.pedestrian_wants_to_cross = False
            shared_state.emergency_active = False

        # Normal green countdown
        for remaining in range(GREEN_TIME, 0, -1):
            if stop_event.is_set():
                return
            with shared_state.data_lock:
                shared_state.remaining_time = remaining
            time.sleep(1)

        # Completed a normal green
        last_normal_index = index
        completed_green_count += 1
        with shared_state.data_lock:
            shared_state.car_cycles_since_ped_crossing = completed_green_count

        # Check emergency queue (FIFO). Service first queued emergency now, if any
        queued_emergency = None
        with shared_state.data_lock:
            if shared_state.emergency_queue:
                queued_emergency = shared_state.emergency_queue.pop(0)
                shared_state.emergency_active = True

        if queued_emergency:
            # Grant exclusive green to queued_emergency
            with shared_state.data_lock:
                shared_state.current_green_light = queued_emergency
                shared_state.pedestrian_wants_to_cross = False
                shared_state.remaining_time = EMERGENCY_TIME
                shared_state.emergency_active = True

            # Emergency countdown: only vehicles from emergency direction will be spawned (spawn loop respects flags)
            for remaining in range(EMERGENCY_TIME, 0, -1):
                if stop_event.is_set():
                    return
                with shared_state.data_lock:
                    shared_state.remaining_time = remaining
                time.sleep(1)

            # End emergency
            with shared_state.data_lock:
                shared_state.emergency_active = False
                shared_state.remaining_time = 0

            # Reset pedestrian eligibility: require two more normals before next pedestrian phase
            completed_green_count = 0
            with shared_state.data_lock:
                shared_state.car_cycles_since_ped_crossing = 0

            # Resume normal sequence based on last_normal_index (the normal light that finished before the emergency)
            index = (last_normal_index + 1) % len(LIGHT_ORDER)
            continue

        # No emergency: check for pedestrian phase
        if completed_green_count >= CYCLES_BEFORE_PEDESTRIAN:
            # Start pedestrian phase (all vehicle lights red)
            with shared_state.data_lock:
                shared_state.current_green_light = "NONE"
                shared_state.pedestrian_wants_to_cross = True
                shared_state.remaining_time = PEDESTRIAN_TIME

            for remaining in range(PEDESTRIAN_TIME, 0, -1):
                if stop_event.is_set():
                    return
                with shared_state.data_lock:
                    shared_state.remaining_time = remaining
                time.sleep(1)

            # End pedestrian phase and reset counters
            with shared_state.data_lock:
                shared_state.pedestrian_wants_to_cross = False
                shared_state.remaining_time = 0
                shared_state.car_cycles_since_ped_crossing = 0
            completed_green_count = 0

            # Continue with next normal direction
            index = (index + 1) % len(LIGHT_ORDER)
            continue

        # Normal continuation
        index = (index + 1) % len(LIGHT_ORDER)


# ------------------------
# GUI and animation (simple top-down layout)
# ------------------------
class TrafficGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("Traffic Light Simulation")
        self.root.geometry("900x720")
        self.root.resizable(False, False)

        self.canvas = tk.Canvas(root, width=880, height=600, bg="#2e2e2e")
        self.canvas.pack(padx=10, pady=10)

        control_frame = tk.Frame(root)
        control_frame.pack(fill="x", pady=(6, 8))

        self.start_btn = tk.Button(control_frame, text="Start Simulation", command=self.start, width=16)
        self.start_btn.pack(side="left", padx=6)
        self.stop_btn = tk.Button(control_frame, text="Stop Simulation", command=self.stop, width=16, state="disabled")
        self.stop_btn.pack(side="left", padx=6)

        # Emergency buttons per direction
        self.em_buttons = {}
        for d in LIGHT_ORDER:
            btn = tk.Button(control_frame, text=f"Emergency {d}", command=lambda dd=d: self.request_emergency(dd), width=14)
            btn.pack(side="left", padx=4)
            self.em_buttons[d] = btn

        self.draw_simple_layout()

        # lights (red + green)
        self.lights = {
            "NORTH": self.make_light(440, 80),
            "SOUTH": self.make_light(440, 520),
            "EAST": self.make_light(780, 300),
            "WEST": self.make_light(100, 300),
        }

        # timers
        self.timer_labels = {
            "NORTH": self.canvas.create_text(440, 60, text="", fill="white", font=("Arial", 10, "bold")),
            "SOUTH": self.canvas.create_text(440, 540, text="", fill="white", font=("Arial", 10, "bold")),
            "EAST": self.canvas.create_text(780, 280, text="", fill="white", font=("Arial", 10, "bold")),
            "WEST": self.canvas.create_text(100, 280, text="", fill="white", font=("Arial", 10, "bold")),
        }

        # pedestrian light and timer
        self.ped_light = self.canvas.create_rectangle(420, 280, 460, 308, fill="darkred", outline="white")
        self.ped_timer = self.canvas.create_text(440, 320, text="", fill="white", font=("Arial", 10, "bold"))
        self.canvas.create_text(440, 260, text="Pedestrian", fill="white", font=("Arial", 9, "bold"))

        # queue indicator
        self.queue_text_id = None

        # running flag
        self.running = False

        # spawn bookkeeping
        self.vehicle_threads_lock = threading.Lock()
        self.vehicle_threads = []

        # update loop
        self.root.after(100, self.update_gui)

    def draw_simple_layout(self):
        c = self.canvas
        # vertical road (center)
        c.create_rectangle(420, 0, 460, 600, fill="#555", outline="")
        # horizontal road (center)
        c.create_rectangle(0, 280, 880, 320, fill="#555", outline="")
        # center square
        c.create_rectangle(430, 280, 450, 320, fill="#333", outline="#222")
        # direction labels
        c.create_text(440, 20, text="NORTH", fill="white")
        c.create_text(440, 580, text="SOUTH", fill="white")
        c.create_text(860, 300, text="EAST", fill="white")
        c.create_text(20, 300, text="WEST", fill="white")

    def make_light(self, x, y):
        red = self.canvas.create_oval(x - 10, y - 10, x + 10, y + 10, fill="darkred", outline="white")
        green = self.canvas.create_oval(x - 10, y + 14, x + 10, y + 34, fill="#033", outline="white")
        return {"red": red, "green": green}

    def set_light(self, direction, state):
        l = self.lights[direction]
        if state == "GREEN":
            self.canvas.itemconfig(l["green"], fill="green")
            self.canvas.itemconfig(l["red"], fill="darkred")
        else:
            self.canvas.itemconfig(l["green"], fill="#033")
            self.canvas.itemconfig(l["red"], fill="red")

    def set_ped_light(self, on):
        self.canvas.itemconfig(self.ped_light, fill="green" if on else "darkred")

    def start(self):
        stop_event.clear()
        self.running = True
        self.start_btn.config(state="disabled")
        self.stop_btn.config(state="normal")

        # start backend worker threads (they monitor shared_state)
        for d in LIGHT_ORDER:
            t = threading.Thread(target=light_behavior, args=(d,), daemon=True)
            t.start()

        # start backend pedestrian logic (user's pedestrian.py)
        t = threading.Thread(target=pedestrian_logic, daemon=True)
        t.start()

        # start controller and spawn loops
        threading.Thread(target=controller_logic, daemon=True).start()
        threading.Thread(target=self.vehicle_spawn_loop, daemon=True).start()
        threading.Thread(target=self.pedestrian_spawn_loop, daemon=True).start()
        threading.Thread(target=self.emergency_monitor_loop, daemon=True).start()

    def stop(self):
        stop_event.set()
        self.running = False
        self.start_btn.config(state="normal")
        self.stop_btn.config(state="disabled")

    def request_emergency(self, direction):
        with shared_state.data_lock:
            if direction not in shared_state.emergency_queue:
                shared_state.emergency_queue.append(direction)
        # show brief queue text
        if self.queue_text_id:
            self.canvas.delete(self.queue_text_id)
        with shared_state.data_lock:
            q = list(shared_state.emergency_queue)
        if q:
            txt = "Emergency queued: " + ", ".join(q)
            self.queue_text_id = self.canvas.create_text(440, 360, text=txt, fill="yellow", font=("Arial", 10, "bold"))
            self.root.after(2000, lambda: (self.canvas.delete(self.queue_text_id), setattr(self, "queue_text_id", None)))

    def vehicle_spawn_loop(self):
        while self.running and not stop_event.is_set():
            with shared_state.data_lock:
                cur = shared_state.current_green_light
                ped = shared_state.pedestrian_wants_to_cross
                emer = shared_state.emergency_active

            # If emergency active, only spawn vehicles from the current (emergency) direction
            if emer and cur in LIGHT_ORDER:
                count = random.choice([1, 1, 2])
                for _ in range(count):
                    if stop_event.is_set():
                        break
                    self.spawn_vehicle(cur)
                    time.sleep(random.uniform(0.6, 1.2))
                continue

            # Normal operation: spawn only when cur is a direction and no pedestrian and no emergency
            if cur in LIGHT_ORDER and (not ped) and (not emer):
                count = random.choice([1, 1, 2])
                for _ in range(count):
                    if stop_event.is_set():
                        break
                    self.spawn_vehicle(cur)
                    time.sleep(random.uniform(0.7, 1.4))
            else:
                time.sleep(0.3)

    def spawn_vehicle(self, direction):
        # yellow rectangles
        color = "yellow"
        w, h = 22, 12

        if direction == "NORTH":
            x, y, dx, dy = 440 - w / 2, -30, 0, 5
            from_dir = "NORTH"
        elif direction == "SOUTH":
            x, y, dx, dy = 440 - w / 2, 610, 0, -5
            from_dir = "SOUTH"
        elif direction == "EAST":
            x, y, dx, dy = 900, 296 - h / 2, -5, 0
            from_dir = "EAST"
        else:  # WEST
            x, y, dx, dy = -40, 296 - h / 2, 5, 0
            from_dir = "WEST"

        car = self.canvas.create_rectangle(x, y, x + w, y + h, fill=color, outline="black")

        def vehicle_thread():
            # approach center
            while not stop_event.is_set():
                self.canvas.move(car, dx, dy)
                self.root.update_idletasks()
                x1, y1, x2, y2 = self.canvas.coords(car)
                midx = (x1 + x2) / 2
                midy = (y1 + y2) / 2
                if 430 < midx < 450 and 280 < midy < 320:
                    break
                time.sleep(0.025)

            # choose turn
            turn = random.choice(["straight", "left", "right"])

            # exit vectors that stay on-road
            if from_dir == "NORTH":
                if turn == "straight":
                    out_dx, out_dy = 0, 5
                elif turn == "left":
                    out_dx, out_dy = -5, 0
                else:
                    out_dx, out_dy = 5, 0
            elif from_dir == "SOUTH":
                if turn == "straight":
                    out_dx, out_dy = 0, -5
                elif turn == "left":
                    out_dx, out_dy = 5, 0
                else:
                    out_dx, out_dy = -5, 0
            elif from_dir == "EAST":
                if turn == "straight":
                    out_dx, out_dy = -5, 0
                elif turn == "left":
                    out_dx, out_dy = 0, -5
                else:
                    out_dx, out_dy = 0, 5
            else:  # WEST
                if turn == "straight":
                    out_dx, out_dy = 5, 0
                elif turn == "left":
                    out_dx, out_dy = 0, 5
                else:
                    out_dx, out_dy = 0, -5

            # move out until off-screen
            steps = 160
            for _ in range(steps):
                if stop_event.is_set():
                    break
                self.canvas.move(car, out_dx, out_dy)
                self.root.update_idletasks()
                time.sleep(0.025)
            try:
                self.canvas.delete(car)
            except Exception:
                pass

        t = threading.Thread(target=vehicle_thread, daemon=True)
        with self.vehicle_threads_lock:
            self.vehicle_threads.append(t)
        t.start()

    def pedestrian_spawn_loop(self):
        while self.running and not stop_event.is_set():
            with shared_state.data_lock:
                ped_active = shared_state.pedestrian_wants_to_cross
            if ped_active:
                for d in LIGHT_ORDER:
                    if stop_event.is_set():
                        break
                    self.spawn_pedestrian(d)
                    time.sleep(0.25)
                # wait until pedestrian phase ends
                while True:
                    if stop_event.is_set():
                        break
                    with shared_state.data_lock:
                        if not shared_state.pedestrian_wants_to_cross:
                            break
                    time.sleep(0.2)
            else:
                time.sleep(0.4)

    def spawn_pedestrian(self, direction):
        # light blue rectangles
        w, h = 10, 14
        color = "lightblue"
        if direction == "NORTH":
            x, y, dx, dy = 430 - w / 2, -30, 0, 3
        elif direction == "SOUTH":
            x, y, dx, dy = 430 - w / 2, 630, 0, -3
        elif direction == "EAST":
            x, y, dx, dy = 900, 296 - h / 2, -3, 0
        else:  # WEST
            x, y, dx, dy = -30, 296 - h / 2, 3, 0

        ped = self.canvas.create_rectangle(x, y, x + w, y + h, fill=color, outline="black")

        def ped_thread():
            while not stop_event.is_set():
                self.canvas.move(ped, dx, dy)
                self.root.update_idletasks()
                x1, y1, x2, y2 = self.canvas.coords(ped)
                if x2 < -40 or x1 > 940 or y2 < -40 or y1 > 640:
                    break
                time.sleep(0.03)
            try:
                self.canvas.delete(ped)
            except Exception:
                pass

        threading.Thread(target=ped_thread, daemon=True).start()

    def emergency_monitor_loop(self):
        while self.running and not stop_event.is_set():
            with shared_state.data_lock:
                emer_active = shared_state.emergency_active
                queue_snapshot = list(shared_state.emergency_queue)
                current = shared_state.current_green_light

            # show queued text briefly
            self.canvas.delete("queue_text")
            if queue_snapshot:
                txt = "Queued emergencies: " + ", ".join(queue_snapshot)
                self.canvas.create_text(440, 360, text=txt, fill="yellow", font=("Arial", 10, "bold"), tag="queue_text")

            if emer_active and current in LIGHT_ORDER:
                # animate a single emergency vehicle crossing straight through
                self.animate_emergency_vehicle(current)

            time.sleep(0.25)

    def animate_emergency_vehicle(self, direction):
        r = 10
        if direction == "NORTH":
            x, y, dx, dy = 440, -30, 0, 8
        elif direction == "SOUTH":
            x, y, dx, dy = 440, 630, 0, -8
        elif direction == "EAST":
            x, y, dx, dy = 900, 300, -8, 0
        else:  # WEST
            x, y, dx, dy = -30, 300, 8, 0

        circle = self.canvas.create_oval(x - r, y - r, x + r, y + r, fill="orange", outline="black")
        while not stop_event.is_set():
            self.canvas.move(circle, dx, dy)
            self.root.update_idletasks()
            x1, y1, x2, y2 = self.canvas.coords(circle)
            if x2 < -40 or x1 > 940 or y2 < -40 or y1 > 640:
                break
            time.sleep(0.03)
        try:
            self.canvas.delete(circle)
        except Exception:
            pass

    def update_gui(self):
        with shared_state.data_lock:
            current = shared_state.current_green_light
            ped = shared_state.pedestrian_wants_to_cross
            rem = getattr(shared_state, "remaining_time", 0)
            em_active = getattr(shared_state, "emergency_active", False)
            queue_snapshot = list(shared_state.emergency_queue)

        for d in LIGHT_ORDER:
            self.set_light(d, "GREEN" if d == current else "RED")
            if d == current and current in LIGHT_ORDER:
                self.canvas.itemconfig(self.timer_labels[d], text=str(rem))
            else:
                self.canvas.itemconfig(self.timer_labels[d], text="")

        # pedestrian light and timer
        self.set_ped_light(ped)
        self.canvas.itemconfig(self.ped_timer, text=str(rem) if ped else "")

        # emergency indicators
        self.canvas.delete("em_q")
        if queue_snapshot:
            qtext = "Queued emergencies: " + ", ".join(queue_snapshot)
            self.canvas.create_text(440, 380, text=qtext, fill="yellow", font=("Arial", 10, "bold"), tag="em_q")

        self.canvas.delete("em_a")
        if em_active:
            self.canvas.create_text(440, 400, text="Emergency active", fill="red", font=("Arial", 10, "bold"), tag="em_a")

        self.root.after(200, self.update_gui)


# ------------------------
# Entry
# ------------------------
def main():
    root = tk.Tk()
    gui = TrafficGUI(root)
    root.protocol("WM_DELETE_WINDOW", lambda: (stop_event.set(), root.destroy()))
    root.mainloop()


if __name__ == "__main__":
    main()

