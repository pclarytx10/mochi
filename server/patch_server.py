"""Run inside the server container. Writes English copies of the files that hold Chinese
text the model or the voice would see. They are mounted over the originals."""
import os

EDITS = {
    # English: a full stop ends a sentence, and streamed replies must keep their spaces.
    "core/providers/tts/base.py": [
        ('        # 取最早的合法句末作为切分点\n',
         '        current_text = self._mark_full_stops(current_text)\n\n        # 取最早的合法句末作为切分点\n'),
        ('            segment_text_raw = current_text[: cut_pos + 1]\n',
         '            segment_text_raw = full_text[self.processed_chars :][: cut_pos + 1]\n'),
        ('    def _get_segment_text(self) -> Optional[str]:\n',
         '''    @staticmethod
    def _mark_full_stops(text: str) -> str:
        "Same-length copy in which English sentence-ending full stops look like Chinese ones."
        abbreviations = {"mr", "mrs", "ms", "dr", "st", "jr", "sr", "vs", "mt", "ft", "etc", "approx"}
        chars = list(text)
        for i, ch in enumerate(chars):
            # Wait for the next character: "3." may still become "3.5".
            if ch != "." or i + 1 >= len(text) or not (text[i + 1].isspace() or text[i + 1] in '"\\\\u201d'):
                continue
            word = text[:i].split()[-1].lstrip('("').lower() if text[:i].split() else ""
            # Skip initials and dotted forms (J., U.S., a.m.) and common abbreviations.
            if "." in word or (len(word) == 1 and word.isalpha()) or word in abbreviations:
                continue
            chars[i] = "\\u3002"
        return "".join(chars)

    def _get_segment_text(self) -> Optional[str]:
'''),
    ],
    "core/connection.py": [
        # The server shares one memory object between connections; give each device its own.
        ('        self.memory.init_memory(\n', '        self.memory = copy.copy(self.memory)\n        self.memory.init_memory(\n'),
        # Keep memory in the prompt for the reply that follows a tool call, too.
        ('if self.memory is not None and query:', 'if self.memory is not None and (query or depth > 0):'),
        # Only clean a streamed piece that ends in a leaked bracket; otherwise keep its spaces and quotes.
        ('new_part = self._clean_response_garbage(new_part)',
         'new_part = (self._clean_response_garbage(new_part)\n'
         '                                                    if new_part.rstrip().endswith(("}", "]")) else new_part)'),
        ('"当用户的请求不匹配其他任何工具时，可用此选项直接回复。将回复内容写在response参数里。"',
         '"Use this to reply directly when no other tool matches. Put the whole reply, in English, in the response argument."'),
        ('"你回复用户的完整内容"', '"Your complete reply to the user, in English"'),
        ('content="给我讲个故事吧"', 'content="Tell me a story."'),
        ('好呀，你想听什么类型的呀？童话、冒险还是搞笑的？选一个我给你开讲~', 'Sure! Would you like a fairy tale, an adventure or a funny one?'),
        ('content="已直接回复"', 'content="Replied."'),
        ('content="拜拜"', 'content="Bye bye."'),
        ('"再见，下次再聊~"}', '"Bye, talk soon!"}'),
        ('content="退出意图已处理"', 'content="Conversation ending."'),
        ('content="再见，下次再聊~"', 'content="Bye, talk soon!"'),
        ('content="[系统提示] 已达到最大工具调用次数限制，请你基于目前已经获取的所有信息，直接给出最终答案。不要再尝试调用任何工具。"',
         'content="[System] The tool call limit is reached. Give your final answer in English from what you have, without calling more tools."'),
        ('result="哎呀，网络遇到点问题，请稍后再试下！"', 'result="Sorry, I had a network problem. Please try again shortly."'),
    ],
    "core/utils/dialogue.py": [('"动作已取消/被打断"', '"The action was cancelled or interrupted."')],
    "core/handle/intentHandler.py": [
        ('result="工具调用超时，请一会再试下哈", response="工具调用超时，请一会再试下哈"',
         'result="That took too long. Please try again shortly.", response="That took too long. Please try again shortly."')],
    "core/providers/tools/unified_tool_manager.py": [
        ('f"工具 {tool_name} 不存在"', 'f"There is no tool called {tool_name}."'),
        ('f"工具类型 {tool_type.value} 的执行器未注册"', 'f"The {tool_type.value} tools are not available."')],
    "core/providers/tools/unified_tool_handler.py": [
        ('"无法解析函数参数"', '"I could not read that request."'), ('response="无响应"', 'response="Nothing came back."')],
    "core/providers/tools/device_mcp/mcp_executor.py": [
        ('"设备端MCP客户端未初始化"', '"The device tools are not set up."'), ('"设备端MCP客户端未准备就绪"', '"The device tools are not ready yet."')],
    "core/providers/tools/server_plugins/plugin_executor.py": [('f"插件函数 {tool_name} 不存在"', 'f"There is no tool called {tool_name}."')],
    "core/handle/receiveAudioHandle.py": [
        ('不好意思，我现在有点事情要忙，明天这个时候我们再聊，约好了哦！明天不见不散，拜拜！', 'Sorry, I have reached my limit for today. Talk to you tomorrow. Goodbye!'),
        ('绑定码格式错误，请检查配置。', 'The binding code is wrong. Please check the settings.'),
        ('请登录控制面板，输入{conn.bind_code}，绑定设备。', 'Please open the control panel and enter {conn.bind_code} to link this device.'),
        ('没有找到该设备的版本信息，请正确配置 OTA地址，然后重新编译固件。', 'This device is not set up correctly. Please check its server address.')],
}

# The RLCD board's idle screen asks for its weather and reminders here.
EDITS["core/api/ota_handler.py"] = [(
    '        """处理 OTA GET 请求"""\n',
    '        """处理 OTA GET 请求"""\n'
    '        if "bulletin" in request.query:\n'
    '            from plugins_func.functions.bulletin_feed import feed\n'
    '            return await feed(request)\n')]

# Chore days ("Tuesday is recycling day") are saved directly, without the model, which
# sometimes claims to have saved them and has not.
EDITS["core/handle/intentHandler.py"].append((
    '    if conn.intent_type == "function_call":\n',
    '''    from plugins_func.functions.mochi_reminders import chore

    if reply := chore(conn.device_id, text):
        conn.sentence_id = str(uuid.uuid4().hex)
        await send_stt_message(conn, text)
        conn.client_abort = False
        conn.dialogue.put(Message(role="user", content=text))
        speak_txt(conn, reply)
        return True

    if conn.intent_type == "function_call":
'''))

outputs = {}
for path, edits in EDITS.items():
    text = open(path, encoding="utf-8").read()
    for old, new in edits:
        assert old in text, (path, old)
        text = text.replace(old, new)
    compile(text, path, "exec")
    outputs[path] = text
for path, text in outputs.items():
    target = os.path.join("/tmp/patches", path)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    open(target, "w", encoding="utf-8").write(text)
print("\n".join(outputs))
