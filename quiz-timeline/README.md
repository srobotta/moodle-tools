# quiz-timeline

`quiz_timeline.py` reads a Moodle quiz log export (the CSV you get from
*Quiz → Results → Logs* / *Reports → Logs*) and renders an **SVG chart** that
shows, over the course of an attempt, which quiz page the user was on.

* **x-axis** – the timeline, from *attempt started* to *attempt submitted*.
* **y-axis** – the quiz page the user was working on.
* **datapoints** – every log entry of the attempt. Hovering a point shows a
  tooltip with the exact time, IP address(es) and action(s).
* Entries that share the **same timestamp are merged** into one datapoint and
  their actions are concatenated (e.g. *started* + *page viewed*).

An attempt is detected via the `attempt with id 'N'` reference Moodle writes
into each event description, so unrelated rows (Safe-Exam-Browser access
denied, course module viewed, …) are ignored automatically. The green marker is
the *start* (`Testversuch gestartet`), the red one the *submit*
(`Testversuch eingereicht`). German and English log exports are both supported,
and if the file contains several attempts each is drawn as its own series.

## Usage

The timeline of a user attempt is achieved by the logs that Moodle writes.

![Screenshot of logs](get_logs.png)

1. In a Moodle course go to the test, click the tab *More* and select *Logs*
2. Select the participant that you want to get the attempts for.
3. Click on the button *Get these logs*.
4. Scroll to the bottom and click the *Download* button to fetch the csv file.

Now use that file to issue the following command:

```sh
python3 -I quiz_timeline.py logs_quiz_attempt_en.csv
# -> writes logs_quiz_attempt_en.svg
```

Options:

| Option            | Description                                   |
|-------------------|-----------------------------------------------|
| `-o, --output`    | Output SVG path (default: input name `.svg`). |
| `-t, --title`     | Chart title.                                  |

The resulting `.svg` is a standalone file – open it in any browser to see the
interactive tooltips (no JavaScript, pure SVG + CSS).

## Requirements

Python 3 standard library only.

Published under the GPLv3 license (see the repository `LICENSE`).
