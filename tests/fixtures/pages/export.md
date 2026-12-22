---
title: Export your data
description: "Limits & formats of exports"
plan: basic
tags: [export, csv]
updated: 2027-06-30
---
<!-- reviewer: check the limits -->
# Export your data {#export}

Exports contain **at most 5,000 rows** &mdash; see [limits][l] and `--limit`.[^1]
A second line of the *same* paragraph.

::: warning Large workspaces
Exports of more than `5000` rows are split.
:::

!!! note "Before you start"
    You need the *Owner* role.

    - Billing contacts cannot export.

> [!IMPORTANT]
> Links expire after 24 hours.

1. Open **Settings**.
2. Select *Export*.
   A nested sentence of step two.
   ```bash
   sample-help export --limit 100
   ```
3. Choose a format:
   * CSV
   * JSON

| Plan | Rows | Price |
| :--- | ---: | --- |
| Basic | 5,000 | $10 |
| Enterprise | 50\|000 | `a|b` |

![Export dialog with two formats](dialog.png "Dialog")

<details>
<summary>Can I export deleted records?</summary>

No. Deleted records are never part of an export.

</details>

<figure><img src="a.png" alt="Chart of rows"><figcaption>Rows per minute</figcaption></figure>

Subtitle
--------

Term with <kbd>Ctrl</kbd>+<kbd>E</kbd> and <span hidden>secret</span> text.\
Next line.

    indented code

{% include "footer.md" %}

<Tabs items={["a"]}>

[l]: limits.md "All limits"
[^1]: The limit is counted per file.
    It has two lines.
