================================================================================
  shmoo_to_html.py  –  Shmoo Datalog to HTML Report Converter
================================================================================

REQUIREMENTS
------------
  Python 3.7 or later  (https://python.org)
  No third-party packages needed – uses only the Python standard library.
  tkinter is included with standard Python on Windows.


--------------------------------------------------------------------------------
QUICK START
--------------------------------------------------------------------------------

  GUI (easiest):
    python shmoo_to_html.py --gui
    - or just double-click shmoo_to_html.py in Explorer

  CLI (one file):
    python shmoo_to_html.py sweep.log
    → Writes sweep.html next to the input file

  CLI (explicit output):
    python shmoo_to_html.py sweep.log report.html


--------------------------------------------------------------------------------
CLI USAGE
--------------------------------------------------------------------------------

  python shmoo_to_html.py [input] [output] [--gui]

  Arguments
  ---------
  input   Path to the shmoo datalog text file.
          Use  -  to read from stdin.
          Omit entirely to launch the GUI.

  output  Path for the output HTML file.
          Use  -  to write to stdout.
          Default: same path as input with .html extension.

  --gui   Force the graphical interface to open regardless of other arguments.

  Examples
  --------
  # Auto-named output (sweep.log → sweep.html)
  python shmoo_to_html.py sweep.log

  # Explicit output path
  python shmoo_to_html.py sweep.log C:\Reports\run42.html

  # Read from stdin, write to file
  some_test_tool.exe | python shmoo_to_html.py - output.html

  # Read from stdin, print HTML to stdout (pipe into another tool)
  python shmoo_to_html.py - - < sweep.log

  # Open GUI directly
  python shmoo_to_html.py --gui


--------------------------------------------------------------------------------
GUI USAGE
--------------------------------------------------------------------------------

  1. Launch:  python shmoo_to_html.py --gui
              (or double-click the .py file if .py is associated with Python)

  2. Input:   Paste the datalog text into the text area,
              OR click "Open file…" to browse to a .log / .txt file.

  3. Output:  The output path is auto-filled next to the loaded file.
              Change it manually or click "Browse…" to pick a location.

  4. Generate: Click "Generate HTML".
               A prompt will ask whether to open the result in your browser.


--------------------------------------------------------------------------------
EXPECTED INPUT FORMAT
--------------------------------------------------------------------------------

  The script looks for three sections anywhere in the input text:

  1. Y-axis DevicePlan sweep declaration (first one found)
     DevicePlan c_vnnaon_prog, sweep -dp c_vnnaon_prog -v 0.42:0.83:0.01

  2. Shmoo grid rows  (value followed by a string of cell characters)
     0.83 DDDDD
     0.63 CCCCC
     0.58 BBBBB
     0.42 AAAAA

  3. X-axis DevicePlan sweep declaration (second DevicePlan found)
     DevicePlan tRef, sweep -dp tRef -v 8.0e-9:12.0e-9:1e-9

  4. Result Legend entries  (optional but recommended)
     A failed | "90039", eid: 0, cat: pre, elt: <element>, lbl: <label>, sig: <signal>
     D failed | "1586538 15/16", eid: 13, cat: main, elt: <element>, lbl: <label>, sig: <signal>

  Cell characters
  ---------------
  .         Pass  (green)
  A         Fail  (blue)
  B         Fail  (orange)
  C         Fail  (amber)
  D         Fail  (red)
  E–H       Fail  (purple / teal / dark green / dark orange)

  Any leading whitespace / tabs in the input are ignored.
  Lines that do not match any pattern are silently skipped.


--------------------------------------------------------------------------------
HTML OUTPUT FEATURES
--------------------------------------------------------------------------------

  • Sweep parameter cards  – both axis DevicePlan names, ranges, and step sizes.
  • Colour-coded shmoo grid  – each cell letter rendered in its own colour.
  • Hover tooltip  – shows exact setpoint values (voltage, time, etc.) and
    the failure label for the cell under the cursor.
  • Colour key  – displayed beside the grid; only letters found in the data
    are shown (plus a pass entry as reference).
  • Full legend table  – all fields from the Result Legend section:
    Failure ID, EID, Category, Element (truncated, full text on hover),
    Label, Signal.
  • Self-contained single file  – open in any browser, no internet needed.


--------------------------------------------------------------------------------
CUSTOMISATION
--------------------------------------------------------------------------------

  Adding new failure letter colours
  ----------------------------------
  Edit the COLOURS dictionary near the top of shmoo_to_html.py:

      COLOURS = {
          '.': ('#1a6b30', '#b0ffb8'),   # pass
          'A': ('#1a5ca0', '#c8e4ff'),   # fail A
          ...
          'Z': ('#500050', '#ffb0ff'),   # add new letters here
      }

  Each entry is  'LETTER': ('background_hex', 'text_hex').


================================================================================
