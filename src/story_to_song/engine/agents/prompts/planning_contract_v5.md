## 本轮输出结构

只返回七个根字段的完整JSON对象，不返回格式说明或示例。原生Schema仍是字段及取值的依据；以下只解释怎样把实际作品放进去。

- song_title：本曲的实际歌名字符串。
- lyrics：带歌词时是唱段对象数组，纯音乐为null。kind标记有独立曲式作用的唱段，不是单行编号；同段多句放在同一个lines数组，换段才另建对象。单句段和作者指定的特殊形式仍允许，不设固定行数。每段kind从intro、verse、pre_chorus、chorus、bridge、outro、interlude、spoken_word中选；lines是本段实际唱词数组，每一项是一句原创唱词字符串，或用于插入作者原句的对象{"source":"lyric_message"}。该对象只会插入原句，不会自动展开其他歌词；直接提供围绕素材写出的完整正文，不用原句引用对象代替所有唱段。复唱段也写出实际内容。作者明确要求只唱原句或特殊形式时遵从。
- lyric_outline：带歌词时是对象，one_thing填写本稿最终想对这个人说的一件事；reference_song为null，或包含title、creator、method的对象，creator无把握时为null。不是字符串，不写额外规划清单；纯音乐为null。
- understanding：面向作者说明方向的字符串，不替代歌词。
- music_mode：已确定的lyrics或instrumental；vocal_gender为male、female或纯音乐时null，与方向一致。
- music_brief：包含genre、emotion、rhythm、vocal、structure、production六个制作短语字符串，instruments为乐器对象数组，每项包含实际name与role字符串；restrictions为实际限制字符串数组，无必要限制为空数组。写出可执行的制作内容，不填占位值；不含唱词。歌词语言与简报语言各按既有约定，不相互覆盖。
