---
name: formal-verification-tla
description: Check code or a design with a model checker (TLA+ with TLC) that tries every order of events. Use when asked to formally verify or model-check something, prove it is safe or correct, check for race conditions or deadlocks, or find out whether it can get stuck or break when things happen twice, late, or in the wrong order. Not for ordinary code review, writing unit tests, or debugging a failure already seen.
---

# Formal verification

Use TLA+ with TLC to model-check the code or design.

1. Take the rules from the requirements, not the code. State any rule you had to assume.
2. Model what the code or design really does, gaps included. Keep it small, but allow repeats, delays and reordering.
3. In a scratch folder, run `java -cp "<path to tla2tools.jar>" tlc2.TLC -config X.cfg X.tla`. Report what TLC actually printed.
4. Break a copy of the model once and confirm TLC reports the rule you expected to fail.
5. Report the rules, the bounds and the result. Say "no violation within these bounds", never "proved". A model of code is not the code itself, so say that too.

On Windows, look for the jar in the folders under `%LOCALAPPDATA%\tla-tools`, and for Java on `PATH`, in `JAVA_HOME` and in JDK folders under `C:\Program Files`. If either is missing, say "not checked" and ask before downloading.
