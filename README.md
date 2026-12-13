# BudsDesk

A Windows desktop app for controlling realme Buds T310 over Bluetooth. Built with Python and Tkinter.

## Features

- Switch between noise cancellation, transparency and normal listening.
- Choose one of four sound presets or tune six EQ bands from −6 to +6 dB.
- Check earbud and case battery levels, with a timestamp for older case readings.
- Save a local nickname and choose a light or dark theme.

## Run on Windows

1. Pair your realme Buds T310 in Windows. Keep T310 in the Bluetooth device name.
2. Install Python 3.10 or newer with Tk. Make sure the Python launcher or the python command works.
3. Double-click **Start.cmd**, then select **Connect**. If startup fails, run **Diagnose.cmd** to see the error.

The app uses the Python standard library. If the control connection fails, close realme Link and any other copy of BudsDesk. To check the case, put both earbuds inside, leave the lid open and select **Check case**. Firmware may omit the case reading.

## Equalizer

**Save on PC** stores the slider positions locally. **Apply to buds** creates or updates a custom profile named BudsDesk on the earbuds. Rename any existing profile with that name first if you want to keep it. Select a built-in preset to switch back.

## Build a standalone Windows executable

Run **Build-Standalone.cmd** on Windows with internet access. It creates a virtual environment and installs PyInstaller. The output is `dist/BudsDesk.exe`.

## Tests

Run `python -m unittest -v` from the project folder. The tests simulate Bluetooth responses and interface actions. Hardware compatibility can vary by firmware.

## Protocol references

- [T310 Control](https://github.com/madesh-ops/realme-buds-control)
- [QuickBuds protocol notes](https://github.com/MageshwarSV/QuickBuds/blob/main/docs/PROTOCOL.md)

BudsDesk is an independent project with no affiliation with realme.
