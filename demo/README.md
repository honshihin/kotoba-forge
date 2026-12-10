# Demo: The Hero at the Village Gate / 《村口的勇者》

A tiny self-made RPG Maker MZ project used as the golden test fixture.
One map, two actors, one apple. All text was written for this demo.

一个自建的极简 MZ 工程，金标准测试夹具：一张图、两名角色、一颗苹果。
全部文本均为本示例原创。

- data/ — Actors / Items / System / CommonEvents / Map001
  - Map001: name box (101), dialogue (401), choices (102/402), MZ plugin
    command (357) with an identifier argument, MV plugin command (356),
    change name / nickname / profile (320/324/325), a 122 script operand
  - System: visible terms, plus switch / variable names and a BGM file
    name that must NOT be extracted
- js/plugins.js — two sample plugins. `DemoGreeting` has a nested JSON
  parameter whose `label` key is an identifier and stays in the source
  language; `OtherPlugin` has a plain text parameter. With no
  `plugin_scope` in the patch tables both may be patched.
  两个示例插件：`DemoGreeting` 的嵌套参数里 `label` 是标识符、保留原文；
  `OtherPlugin` 只有一个普通文本参数。补丁表未设 `plugin_scope` 时两者都可被补丁。
- expected/translations.json — reference JA -> ZH translation for exactly
  the strings `kotoba extract` finds (a test keeps the two in sync)
