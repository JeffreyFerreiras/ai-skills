---
name: deepen-prompt
description: Deepen an existing task prompt and carry it out. Use when asked to bring expert methods, primary material, and independent checks to the task while preserving its scope.
---

# Deepen a prompt

Use the prompt the user supplies or clearly refers to in the conversation. If
there is no identifiable task, ask for the prompt or task. Preserve its goal,
deliverable, audience, constraints, and permissions. Improve how the work is
done and checked within those limits.

Use these four questions to rewrite the prompt as a working instruction.
Keep the added work proportionate to the assignment.

1. **Omitted professional work.** Name what a top practitioner in the field
   would do that the prompt currently leaves out. Explain how it would improve
   the requested result. Prioritize the step with the greatest effect on quality.
2. **Primary material.** Name the closest usable material to the underlying
   event, object, or decision. Identify what to work from, such as original
   records, measurements, source code, interview transcripts, or the artifact
   itself. If direct material is unavailable, name the best accessible fallback
   and what it leaves uncertain.
3. **Methods and tools.** Name the specific procedure and tools a practitioner
   would use on that material. Say what each is for. If access is uncertain,
   make the method conditional or give a feasible equivalent.
4. **Independent verification.** Name what would show the result is right
   without relying on the user or the assistant's judgment. Identify an
   external record, established standard, repeatable test, or independent
   reviewer and say what would count as passing. If only a partial check is
   possible, say what it can establish and what remains uncertain.

Carry out the rewritten prompt in the same turn. Work from the available
material, apply the chosen method, and run the feasible checks. Return the
original deliverable in the requested format. Report any missing evidence or
access that limits the result.

If the user asks to see the rewritten prompt, include it. Stop at the rewrite
only when the user explicitly asks for the prompt alone or asks to review it
before execution.
