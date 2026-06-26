"""Graphical User Interface for the FrED device (external-CV variant).

The fiber diameter is measured on an external computer and streamed to the
Raspberry Pi over WiFi (see ``external_diameter.py``). This interface therefore
has no camera feed and no image-processing controls; the space they used to
occupy is given to larger Diameter, DC Motor and Temperature graphs and to the
device controls and export options.
"""
from PyQt5.QtWidgets import (QApplication, QWidget, QLabel, QDoubleSpinBox,
                             QSlider, QPushButton, QMessageBox, QLineEdit,
                             QGroupBox, QVBoxLayout, QHBoxLayout, QFormLayout,
                             QScrollArea, QSizePolicy)
from PyQt5.QtCore import QTimer, Qt
from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure

from database import Database
from external_diameter import ExternalDiameter


class UserInterface():
    """Graphical User Interface Class"""

    BUTTON_STYLE = ("background-color: #3a3a3a; color: white; font-size: 14px; "
                    "font-weight: bold; padding: 6px; border: 1px solid #222222; "
                    "border-radius: 4px;")

    STOP_BUTTON_STYLE = ("background-color: #8a1f1f; color: white; "
                         "font-size: 14px; font-weight: bold; padding: 6px; "
                         "border: 1px solid #5c0000; border-radius: 4px;")

    def __init__(self) -> None:
        self.app = QApplication([])
        self.window = QWidget()

        # --- Control / device state flags --------------------------------- #
        self.device_started = False
        self.start_motor_calibration = False
        self.heater_open_loop_enabled = False
        self.dc_motor_open_loop_enabled = False
        self.dc_motor_close_loop_enabled = False
        self.diameter_loop_enabled = False
        self.break_level1_enabled = False
        self.break_level2_enabled = False
        self.break_level3_enabled = False

        # Per-subsystem stop/monitor state (read by the hardware-control loop)
        self.fan_enabled = True              # False -> fan held at 0% duty
        self.monitor_mode_enabled = False    # read-only: graph with no output
        self.stepper_stop_requested = False  # one-shot: zero the stepper output
        self.heater_stop_requested = False   # one-shot: zero the heater output
        self.dc_motor_stop_requested = False # one-shot: zero the spooler output

        # --- Plots -------------------------------------------------------- #
        self.diameter_plot = self.Plot("Diameter", "Diameter (mm)")
        self.motor_plot = self.Plot("DC Spooling Motor", "Speed (RPM)")
        self.temperature_plot = self.Plot("Temperature", "Temperature (C)")

        # --- Controls (widgets created, laid out later) ------------------- #
        self._create_controls()

        # --- External diameter source (WiFi stream, replaces the camera) -- #
        self.diameter_source = ExternalDiameter(self.target_diameter, self)

        # --- Assemble window ---------------------------------------------- #
        self._build_layout()
        self.window.setWindowTitle("MIT FrED - External CV")
        self.window.setGeometry(80, 60, 1600, 1000)
        self.window.setMinimumSize(1200, 800)
        self.app.aboutToQuit.connect(self.diameter_source.close)

    # ==================================================================== #
    # Widget creation
    # ==================================================================== #
    def _create_controls(self) -> None:
        """Create every control widget and store it as an attribute."""
        # Diameter target
        self.target_diameter = QDoubleSpinBox()
        self.target_diameter.setMinimum(0.3)
        self.target_diameter.setMaximum(0.6)
        self.target_diameter.setValue(0.35)
        self.target_diameter.setSingleStep(0.01)
        self.target_diameter.setDecimals(2)

        # Extrusion (stepper) motor speed
        self.extrusion_motor_speed = QDoubleSpinBox()
        self.extrusion_motor_speed.setMinimum(0.0)
        self.extrusion_motor_speed.setMaximum(20.0)
        self.extrusion_motor_speed.setValue(0.0)
        self.extrusion_motor_speed.setSingleStep(0.1)
        self.extrusion_motor_speed.setDecimals(2)

        # Temperature controls
        self.target_temperature_label = QLabel("Temperature Setpoint (C)")
        self.target_temperature = QSlider(Qt.Horizontal)
        self.target_temperature.setMinimum(65)
        self.target_temperature.setMaximum(150)
        self.target_temperature.setValue(95)
        self.target_temperature.valueChanged.connect(self.update_temperature_slider_label)

        self.temperature_kp = self._make_spinbox(0.0, 2.0, 1.0, 0.001, 5)
        self.temperature_ki = self._make_spinbox(0.0, 2.0, 0.001, 0.001, 5)
        self.temperature_kd = self._make_spinbox(0.0, 2.0, 0.05, 0.001, 5)

        # Heater open-loop PWM
        self.heater_open_loop_pwm = self._make_spinbox(0, 100, 0, 1, 0)

        # Fan
        self.fan_duty_cycle_label = QLabel("Fan Duty Cycle (%)")
        self.fan_duty_cycle = QSlider(Qt.Horizontal)
        self.fan_duty_cycle.setMinimum(0)
        self.fan_duty_cycle.setMaximum(100)
        self.fan_duty_cycle.setValue(30)
        self.fan_duty_cycle.valueChanged.connect(self.update_fan_slider_label)

        # DC (spooling) motor controls
        self.dc_motor_pwm = self._make_spinbox(0, 100, 0, 1, 0)
        self.motor_setpoint = self._make_spinbox(0, 60, 30, 1, 1)
        self.motor_kp = self._make_spinbox(0, 10, 0.50, 0.01, 3)
        self.motor_ki = self._make_spinbox(0, 10, 0.50, 0.01, 3)
        self.motor_kd = self._make_spinbox(0, 10, 0.05, 0.01, 3)

        # Data export
        self.csv_filename = QLineEdit()
        self.csv_filename.setPlaceholderText("Enter a file name")

        # Diameter source status
        self.connection_status_label = QLabel("Diameter source: starting...")
        self.connection_status_label.setWordWrap(True)

        # WiFi hotspot / connection details the laptop needs (filled in live)
        self.connection_info_label = QLabel("Reading network info...")
        self.connection_info_label.setWordWrap(True)
        self.connection_info_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.connection_info_label.setStyleSheet(
            "background-color: #1e1e1e; color: #e0e0e0; font-size: 13px; "
            "padding: 8px; border: 1px solid #444444; border-radius: 4px;")

    @staticmethod
    def _make_spinbox(minimum, maximum, value, step, decimals) -> QDoubleSpinBox:
        box = QDoubleSpinBox()
        box.setMinimum(minimum)
        box.setMaximum(maximum)
        box.setSingleStep(step)
        box.setDecimals(decimals)
        box.setValue(value)
        return box

    # ==================================================================== #
    # Layout
    # ==================================================================== #
    def _build_layout(self) -> None:
        root = QHBoxLayout()

        # ---- Left: the three graphs, stacked and enlarged ---------------- #
        plots_panel = QVBoxLayout()
        for plot in (self.diameter_plot, self.motor_plot, self.temperature_plot):
            plot.setMinimumHeight(260)
            plot.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
            plots_panel.addWidget(plot)
        root.addLayout(plots_panel, 3)

        # ---- Right: scrollable controls ---------------------------------- #
        controls = QVBoxLayout()
        controls.addWidget(self._build_diameter_group())
        controls.addWidget(self._build_monitor_group())
        controls.addWidget(self._build_temperature_group())
        controls.addWidget(self._build_spooler_group())
        controls.addWidget(self._build_extruder_group())
        controls.addWidget(self._build_fan_group())
        controls.addWidget(self._build_export_group())
        controls.addStretch(1)

        controls_host = QWidget()
        controls_host.setLayout(controls)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(controls_host)
        scroll.setMinimumWidth(440)
        scroll.setMaximumWidth(560)
        root.addWidget(scroll, 1)

        self.window.setLayout(root)

    def _build_diameter_group(self) -> QGroupBox:
        box = QGroupBox("Diameter (External CV - WiFi)")
        layout = QVBoxLayout()

        wifi_title = QLabel("Connect the laptop over WiFi:")
        wifi_title.setStyleSheet("font-weight: bold;")
        layout.addWidget(wifi_title)
        layout.addWidget(self.connection_info_label)

        self.connection_status_label.setStyleSheet("font-weight: bold;")
        layout.addWidget(self.connection_status_label)

        diameter_loop = QPushButton("Start Diameter/Camera Loop")
        diameter_loop.setStyleSheet(self.BUTTON_STYLE)
        diameter_loop.clicked.connect(self.set_diameter_loop)
        layout.addWidget(diameter_loop)

        form = QFormLayout()
        form.addRow("Target Diameter (mm)", self.target_diameter)
        layout.addLayout(form)

        box.setLayout(layout)
        return box

    def _build_temperature_group(self) -> QGroupBox:
        box = QGroupBox("Extruder Heater (Temperature)")
        layout = QVBoxLayout()

        layout.addWidget(self.target_temperature_label)
        layout.addWidget(self.target_temperature)

        form = QFormLayout()
        form.addRow("Temperature Kp", self.temperature_kp)
        form.addRow("Temperature Ki", self.temperature_ki)
        form.addRow("Temperature Kd", self.temperature_kd)
        form.addRow("Heater Open Loop PWM (%)", self.heater_open_loop_pwm)
        layout.addLayout(form)

        buttons = QHBoxLayout()
        start_device = QPushButton("Start Temperature Close Loop")
        start_device.setStyleSheet(self.BUTTON_STYLE)
        start_device.clicked.connect(self.set_start_device)
        heater_open_loop = QPushButton("Start Heater Open Loop")
        heater_open_loop.setStyleSheet(self.BUTTON_STYLE)
        heater_open_loop.clicked.connect(self.set_heater_open_loop)
        buttons.addWidget(start_device)
        buttons.addWidget(heater_open_loop)
        layout.addLayout(buttons)

        stop_heater = QPushButton("STOP Heater")
        stop_heater.setStyleSheet(self.STOP_BUTTON_STYLE)
        stop_heater.clicked.connect(self.set_stop_heater)
        layout.addWidget(stop_heater)

        box.setLayout(layout)
        return box

    def _build_spooler_group(self) -> QGroupBox:
        box = QGroupBox("Spooling DC Motor")
        layout = QVBoxLayout()

        form = QFormLayout()
        form.addRow("Motor Setpoint (RPM)", self.motor_setpoint)
        form.addRow("Motor Kp", self.motor_kp)
        form.addRow("Motor Ki", self.motor_ki)
        form.addRow("Motor Kd", self.motor_kd)
        form.addRow("DC Motor PWM (%)", self.dc_motor_pwm)
        layout.addLayout(form)

        buttons = QHBoxLayout()
        motor_close_loop = QPushButton("Start Motor Close Loop")
        motor_close_loop.setStyleSheet(self.BUTTON_STYLE)
        motor_close_loop.clicked.connect(self.set_motor_close_loop)
        dc_motor_open_loop = QPushButton("Start DC Motor Open Loop")
        dc_motor_open_loop.setStyleSheet(self.BUTTON_STYLE)
        dc_motor_open_loop.clicked.connect(self.set_dc_motor_open_loop)
        buttons.addWidget(motor_close_loop)
        buttons.addWidget(dc_motor_open_loop)
        layout.addLayout(buttons)

        stop_motor = QPushButton("STOP Spooling Motor")
        stop_motor.setStyleSheet(self.STOP_BUTTON_STYLE)
        stop_motor.clicked.connect(self.set_stop_motor)
        layout.addWidget(stop_motor)

        box.setLayout(layout)
        return box

    def _build_extruder_group(self) -> QGroupBox:
        box = QGroupBox("Extrusion Motor (Stepper)")
        layout = QVBoxLayout()
        form = QFormLayout()
        form.addRow("Extrusion Motor Speed (RPM)", self.extrusion_motor_speed)
        layout.addLayout(form)

        stop_stepper = QPushButton("STOP Stepper")
        stop_stepper.setStyleSheet(self.STOP_BUTTON_STYLE)
        stop_stepper.clicked.connect(self.set_stop_stepper)
        layout.addWidget(stop_stepper)

        box.setLayout(layout)
        return box

    def _build_fan_group(self) -> QGroupBox:
        box = QGroupBox("Cooling Fan")
        layout = QVBoxLayout()
        layout.addWidget(self.fan_duty_cycle_label)
        layout.addWidget(self.fan_duty_cycle)

        self.fan_toggle_btn = QPushButton("STOP Fan")
        self.fan_toggle_btn.setStyleSheet(self.STOP_BUTTON_STYLE)
        self.fan_toggle_btn.clicked.connect(self.toggle_fan)
        layout.addWidget(self.fan_toggle_btn)

        box.setLayout(layout)
        return box

    def _build_monitor_group(self) -> QGroupBox:
        box = QGroupBox("Passive Monitoring (read-only)")
        layout = QVBoxLayout()
        info = QLabel("Graph the heater temperature and spooler RPM with NO "
                      "output driven to the system (no heating, no motors). "
                      "Useful to watch how the temperature behaves on its own.")
        info.setWordWrap(True)
        layout.addWidget(info)

        self.monitor_btn = QPushButton("Start Monitoring (no output)")
        self.monitor_btn.setStyleSheet(self.BUTTON_STYLE)
        self.monitor_btn.clicked.connect(self.toggle_monitor)
        layout.addWidget(self.monitor_btn)

        box.setLayout(layout)
        return box

    def _build_export_group(self) -> QGroupBox:
        box = QGroupBox("Data Export")
        layout = QVBoxLayout()
        layout.addWidget(self.csv_filename)
        download_csv = QPushButton("Download CSV File")
        download_csv.setStyleSheet(self.BUTTON_STYLE)
        download_csv.clicked.connect(self.set_download_csv)
        layout.addWidget(download_csv)
        box.setLayout(layout)
        return box

    # ==================================================================== #
    # Slot handlers
    # ==================================================================== #
    def update_temperature_slider_label(self, value) -> None:
        self.target_temperature_label.setText(f"Temperature: {value} C")

    def update_fan_slider_label(self, value) -> None:
        self.fan_duty_cycle_label.setText(f"Fan Duty Cycle: {value} %")

    def set_heater_open_loop(self) -> None:
        if self._block_if_monitoring():
            return
        if self.device_started:
            QMessageBox.warning(self.app.activeWindow(), "Control Error",
                "Cannot start open loop control while close loop is running.\n"
                "Please restart the program.")
            return
        self.heater_open_loop_enabled = not self.heater_open_loop_enabled
        state = "started" if self.heater_open_loop_enabled else "stopped"
        QMessageBox.information(self.app.activeWindow(),
            "Heater Control", f"Heater open loop control {state}.")

    def set_dc_motor_open_loop(self) -> None:
        if self._block_if_monitoring():
            return
        if self.dc_motor_close_loop_enabled:
            QMessageBox.warning(self.app.activeWindow(), "Control Error",
                "Cannot enable open loop control while close loop is active.\n"
                "Please restart the program.")
            return
        self.dc_motor_open_loop_enabled = not self.dc_motor_open_loop_enabled
        state = "started" if self.dc_motor_open_loop_enabled else "stopped"
        QMessageBox.information(self.app.activeWindow(),
            "DC Motor Control", f"DC Motor open loop control {state}.")

    def set_motor_close_loop(self) -> None:
        if self._block_if_monitoring():
            return
        if self.dc_motor_open_loop_enabled:
            QMessageBox.warning(self.app.activeWindow(), "Control Error",
                "Cannot start Close Loop while Open Loop is running.\n"
                "Please stop Open Loop control first.")
            return
        self.dc_motor_close_loop_enabled = not self.dc_motor_close_loop_enabled
        state = "started" if self.dc_motor_close_loop_enabled else "stopped"
        QMessageBox.information(self.app.activeWindow(),
            "Motor Control", f"Motor close loop control {state}.")

    def set_diameter_loop(self) -> None:
        """Start/stop graphing the diameter streamed from the external CV."""
        self.diameter_loop_enabled = not self.diameter_loop_enabled
        state = "started" if self.diameter_loop_enabled else "stopped"
        QMessageBox.information(self.app.activeWindow(),
            "Diameter Loop", f"Diameter loop {state}.")

    def set_start_device(self) -> None:
        if self._block_if_monitoring():
            return
        if self.heater_open_loop_enabled:
            QMessageBox.warning(self.app.activeWindow(), "Control Error",
                "Cannot start Close Loop while open loop control is running.\n"
                "Please restart the program.")
            return
        QMessageBox.information(self.app.activeWindow(), "Device Start",
            "Device is starting.")
        self.device_started = True

    # ------------------------------------------------------------------ #
    # Per-subsystem STOP buttons (stop without closing the program)
    # ------------------------------------------------------------------ #
    def set_stop_heater(self) -> None:
        """Turn the heater off (both open- and closed-loop heating)."""
        self.device_started = False
        self.heater_open_loop_enabled = False
        self.heater_stop_requested = True
        QMessageBox.information(self.app.activeWindow(),
            "Heater", "Heater stopped. Restart it with one of the heater "
            "buttons when you are ready.")

    def set_stop_stepper(self) -> None:
        """Stop the extrusion stepper (set its speed to 0 and zero the output)."""
        self.extrusion_motor_speed.setValue(0.0)
        self.stepper_stop_requested = True
        QMessageBox.information(self.app.activeWindow(),
            "Stepper", "Extrusion stepper stopped (speed set to 0). Raise the "
            "Extrusion Motor Speed to run it again.")

    def set_stop_motor(self) -> None:
        """Stop the DC spooling motor (both open- and closed-loop)."""
        self.dc_motor_open_loop_enabled = False
        self.dc_motor_close_loop_enabled = False
        self.dc_motor_stop_requested = True
        QMessageBox.information(self.app.activeWindow(),
            "Spooling Motor", "Spooling motor stopped. Restart it with one of "
            "the motor buttons when you are ready.")

    def toggle_fan(self) -> None:
        """Stop or resume the cooling fan without losing its slider setting."""
        self.fan_enabled = not self.fan_enabled
        if self.fan_enabled:
            self.fan_toggle_btn.setText("STOP Fan")
            self.fan_toggle_btn.setStyleSheet(self.STOP_BUTTON_STYLE)
        else:
            self.fan_toggle_btn.setText("Start Fan")
            self.fan_toggle_btn.setStyleSheet(self.BUTTON_STYLE)

    # ------------------------------------------------------------------ #
    # Passive monitoring (graph temperature / RPM with no output)
    # ------------------------------------------------------------------ #
    def _block_if_monitoring(self) -> bool:
        """Refuse to start a control loop while monitor mode is active."""
        if self.monitor_mode_enabled:
            QMessageBox.warning(self.app.activeWindow(), "Monitoring active",
                "Passive Monitoring is on (no output is driven). Stop "
                "monitoring first, then start the control loop.")
            return True
        return False

    def toggle_monitor(self) -> None:
        """Enter/leave read-only monitoring of temperature and spooler RPM."""
        self.monitor_mode_enabled = not self.monitor_mode_enabled
        if self.monitor_mode_enabled:
            # Make sure nothing is driving the system before we observe it.
            self.device_started = False
            self.heater_open_loop_enabled = False
            self.dc_motor_open_loop_enabled = False
            self.dc_motor_close_loop_enabled = False
            self.extrusion_motor_speed.setValue(0.0)
            self.heater_stop_requested = True
            self.stepper_stop_requested = True
            self.dc_motor_stop_requested = True
            self.monitor_btn.setText("Stop Monitoring")
            self.monitor_btn.setStyleSheet(self.STOP_BUTTON_STYLE)
            QMessageBox.information(self.app.activeWindow(), "Monitoring",
                "Monitoring started: temperature and spooler RPM are graphed "
                "with NO output driven to the system.")
        else:
            self.monitor_btn.setText("Start Monitoring (no output)")
            self.monitor_btn.setStyleSheet(self.BUTTON_STYLE)
            QMessageBox.information(self.app.activeWindow(), "Monitoring",
                "Monitoring stopped.")

    def set_download_csv(self) -> None:
        QMessageBox.information(self.app.activeWindow(), "Download CSV",
                                "Downloading CSV file.")
        Database.generate_csv(self.csv_filename.text())

    def show_message(self, title: str, message: str) -> None:
        QMessageBox.information(self.app.activeWindow(), title, message)

    # ==================================================================== #
    # Plot widget
    # ==================================================================== #
    class Plot(FigureCanvas):
        def __init__(self, title: str, y_label: str) -> None:
            self.figure = Figure()
            self.axes = self.figure.add_subplot(111)
            super(UserInterface.Plot, self).__init__(self.figure)
            self.axes.set_title(title)
            self.axes.set_xlabel("Time (s)")
            self.axes.set_ylabel(y_label)
            self.progress_line, = self.axes.plot([], [], lw=2, label=title)
            self.setpoint_line, = self.axes.plot([], [], lw=2, color='r',
                                                 label=f'Target {title}')
            self.axes.legend()
            self.x_data = []
            self.y_data = []
            self.setpoint_data = []

        def update_plot(self, x: float, y: float, setpoint: float) -> None:
            self.x_data.append(x)
            self.y_data.append(y)
            self.setpoint_data.append(setpoint)
            self.progress_line.set_label(f"{self.axes.get_title()}: {y:.2f}")
            self.axes.legend()
            self.progress_line.set_data(self.x_data, self.y_data)
            self.setpoint_line.set_data(self.x_data, self.setpoint_data)
            self.axes.relim()
            self.axes.autoscale_view()
            self.draw()

    # ==================================================================== #
    # GUI lifecycle
    # ==================================================================== #
    def _update_connection_status(self) -> None:
        info = self.diameter_source.connection_info()
        ips = info["all_ips"] or [info["ip"]]
        ip_line = info["ip"]
        if len(ips) > 1:
            others = ", ".join(ip for ip in ips if ip != info["ip"])
            ip_line = f"{info['ip']}   (also: {others})"
        client_line = (f"Laptop connected: {info['client']}"
                       if info["client"] else "Laptop: not connected yet")
        self.connection_info_label.setText(
            f"1) Join WiFi network:  {info['ssid']}\n"
            f"     password:  {info['password']}\n"
            f"2) In the laptop app, connect to:\n"
            f"     IP:  {ip_line}\n"
            f"     Port:  {info['port']}\n"
            f"{client_line}")

        text = self.diameter_source.status_text()
        if self.diameter_loop_enabled:
            text += "  |  loop: ON"
        self.connection_status_label.setText(text)
        if self.diameter_source.is_streaming():
            color = "green"
        elif self.diameter_source.connected:
            color = "orange"
        else:
            color = "red"
        self.connection_status_label.setStyleSheet(
            f"font-weight: bold; color: {color};")

    def start_gui(self) -> None:
        self.status_timer = QTimer()
        self.status_timer.timeout.connect(self._update_connection_status)
        self.status_timer.start(500)
        self.window.show()
        self.app.exec_()
