# How to read a Use Case Map

A Use Case Map (UCM) shows how the work of a process flows through the roles
that do it. The files `.jucm` hold such maps; jUCMNav opens and edits them.
The pictures can show the same model in the style of BPMN instead.

| On the map | In BPMN style | Meaning |
|---|---|---|
| Filled circle | Start event | Where cases start |
| Bar at the end of a path | End event | Where they end |
| Cross on a path, with a name | Task | A *responsibility*: an activity of the log |
| Box around a part of the path | Lane | A *component*: the role or performer of those activities |
| Path that splits | Exclusive gateway | An *OR-fork*: each case takes one branch |
| Path that comes together | Exclusive gateway | An *OR-join*. With a path going back, it makes a loop |
| Bar that splits a path | Parallel gateway | An *AND-fork*: all the branches are followed, in any order |
| Bar that joins paths | Parallel gateway | An *AND-join*: waits for all the branches |
| Diamond | Task with [+] | A *stub*: a part of the process shown on its own map, a *sub-map* |

**Scenarios.** A scenario is one route through the maps. It stands for the
cases that took this route; cases that differ only in the order of parallel
activities are in the same scenario. In jUCMNav, running a scenario colours
its route.

**What a map does not say.**

- An activity that is missing from the map can be in the log: rare behaviour
  is left out as noise. The number of cases that do not fit says how much.
- A map shows what the log recorded, not the procedure that was intended.
- The figures shown on pointing at an element are those of the log. The route
  of a scenario is a run of the model, where a loop is repeated a limited
  number of times.
