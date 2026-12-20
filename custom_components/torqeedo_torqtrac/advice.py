"""Short advice for each error code, condensed from the official app."""

_SERVICE = "If it keeps happening, contact Torqeedo Service."
_CALIBRATE = (
    "Recalibrate the tiller or remote throttle: hold its cal (or unit) button for 10 "
    f"seconds, follow the display, then turn the system off and on. {_SERVICE}"
)
_CABLES = (
    "Check the cables and connectors for dirt, damage or corrosion, then turn the motor "
    f"off and on. {_SERVICE}"
)
_TIPPED = "Lower the motor, then press the on/off button to reset it."
_CHARGER = (
    "Use only the Torqeedo charger for this motor. If you already are, leave the battery "
    f"for a few hours. {_SERVICE}"
)
_UNPLUG = (
    "Disconnect the charger, then switch the battery off and on. Use only a Torqeedo charger."
)

ERROR_ADVICE: dict[int, str] = {
    2: "Let the motor cool for about 10 minutes. Contact Torqeedo Service after the trip.",
    3: _TIPPED,
    4: _TIPPED,
    5: (
        "Disconnect the motor from its battery or turn off the main switch first. Clear the "
        "blockage, turn the propeller one full turn by hand, then reconnect."
    ),
    6: "The battery is low. After a stop, the motor may still run very slowly.",
    7: "Continue slowly. Contact Torqeedo Service after the trip.",
    8: "Let the electronics cool for about 10 minutes. Contact Torqeedo Service after the trip.",
    21: _CALIBRATE,
    22: _CALIBRATE,
    23: _CALIBRATE,
    30: _CABLES,
    32: _CABLES,
    41: _CHARGER,
    42: _CHARGER,
    43: "Charge the battery as soon as possible. After a stop, the motor may still run very slowly.",
    45: (
        "Turn the system off and on, then continue slowly. Battery level and range may not "
        f"work until the next charge. {_SERVICE}"
    ),
    46: "The battery or electronics are too hot or too cold. Wait for the temperature to settle.",
    48: "Let the battery cool. Charging resumes between 0 and 45 °C.",
    70: (
        "The battery is outside its charging range of 0 to 55 °C. Disconnect the charger to "
        "help it cool, then switch the battery off and on."
    ),
    71: (
        "The battery is outside its operating range of 0 to 55 °C. Stop using it until the "
        "temperature settles, then switch it off and on."
    ),
    72: "Let the battery cool, then switch it off and on.",
    73: (
        "More than 180 A is being drawn. Find and remove the cause, then switch the battery "
        "off and on."
    ),
    74: _UNPLUG,
    75: "Contact Torqeedo Service.",
    76: "Charge the battery, using only a Torqeedo charger.",
    77: _UNPLUG,
    78: _UNPLUG,
    79: "Contact Torqeedo Service.",
    80: "Contact Torqeedo Service.",
    81: (
        "The battery senses water. Make sure the top of it is dry, including the water "
        "sensor, then switch it off and on."
    ),
    82: "Charge each battery to 100% on its own before the next trip.",
    83: (
        "The batteries have different software versions. You can continue, but contact "
        "Torqeedo Service for an update."
    ),
    84: (
        "The motor still works, but only the voltage is shown. Check the batteries and data "
        "cables, then repeat battery enumeration as described in the battery manual."
    ),
    85: "Leave the charger connected for at least 24 hours after the battery is full.",
}
