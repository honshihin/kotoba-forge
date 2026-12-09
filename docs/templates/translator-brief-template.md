# Translator brief / 派单模板

Read batch-NNN.json, translate every "jp" into the target language, and
write batch-NNN-zh.json: same array, keep id/kind/jp, add "zh"; add a
"note" field to any entry you are unsure about.

逐条翻译 batch-NNN.json 的 jp，写出 batch-NNN-zh.json：保留 id/kind/jp，
新增 zh；拿不准的条目加 note 说明。

Hard rules / 硬规矩:
1. Natural language, no machine-translation stiffness. 自然的人话，不要机翻腔。
2. Control codes survive verbatim and in place: \c[..], \C[..], \n[..],
   \N[..], \v[..], \V[..], \I[..], \G, \{, \}; the count of \n breaks
   matches the source. 控制符原样保留、位置对应，换行段数与原文一致。
3. The locked glossary wins. 术语以锁版术语表为准。
4. Runtime references like \n[1] are NOT replaced with translated names.
   \n[1] 这类运行时引用原样保留。
5. Entries whose first_ref contains "plugin." may be runtime
   identifiers — flag them in note instead of guessing.
   first_ref 含 plugin. 的条目可能为内部标识符，在 note 里标出、不要猜。
