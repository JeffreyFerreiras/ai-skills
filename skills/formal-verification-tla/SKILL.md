---
name: formal-verification-tla
description: Check a technical design, plan or spec with a model checker (TLA+) that tries every order of events. Use when asked to formally verify a design, prove it is safe, or see whether it can get stuck or break when events repeat, arrive late or happen out of order. Not for real code (use create-formal-verification-skill) or ordinary design review.
---

# Formal verification

Check the design with TLA+ and TLC. For real code, use `create-formal-verification-skill`.

1. List every action and the rules each must keep, taken from the requirements. Mark assumed ones.
2. Model what the design says, gaps included. Keep it small, but allow repeats, delays and reordering.
3. In a scratch folder, run `java -cp "<path to tla2tools.jar>" tlc2.TLC -config X.cfg X.tla`. Report what TLC actually printed.
4. Break a copy of the model once and confirm TLC reports the rule you expected to fail.
5. Report the bounds, the result and the plain list of actions and rules, for later code checks to reuse. Say "no violation within these bounds", never "proved", and that the code is unchecked.

On Windows, look for the jar in the folders under `%LOCALAPPDATA%\tla-tools`, and for Java on `PATH`, in `JAVA_HOME` and in JDK folders under `C:\Program Files`. If either is missing, say "not checked" and ask before downloading.
