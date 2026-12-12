from flask import Blueprint, request, Response, stream_with_context
import requests
import json
import time
from config import (
    get_system_prompt,
    MODEL_NAME,
    MAX_TOKENS,
    TEMPERATURE,
    TOP_P,
    TOP_K,
    THINKING_BUDGET,
    VISION_TOKEN_BUDGET,
    VIDEO_VISION_TOKEN_BUDGET,
    MAX_IMAGES,
    MAX_VIDEOS,
    ENABLE_VIDEO_AUDIO,
    VLLM_URL,
    SEARCH_MAX_RESULTS,
    SEARCH_REGION,
    SEARCH_BACKEND,
    SEARCH_TIMEOUT,
    MAX_TOOL_ROUNDS,
)
from audio import transcribe_video_audio
from search import WEB_SEARCH_TOOL, web_search

api_bp = Blueprint('api', __name__)


def _execute_tool_call(tool_call):
    func = tool_call.get("function", {})
    name = func.get("name", "")
    raw_args = func.get("arguments", "") or "{}"

    try:
        args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
        if not isinstance(args, dict):
            args = {}
    except json.JSONDecodeError as e:
        return name, "", f"도구 인자 JSON 파싱 오류: {e}"

    if name == "web_search":
        query = str(args.get("query", "")).strip()
        timelimit = args.get("timelimit")
        result = web_search(
            query,
            timelimit=timelimit,
            max_results=SEARCH_MAX_RESULTS,
            region=SEARCH_REGION,
            backend=SEARCH_BACKEND,
            timeout=SEARCH_TIMEOUT,
        )
        return name, query, result

    return name, "", f"지원하지 않는 도구입니다: {name}"


@api_bp.route('/ask', methods=['POST'])
def ask():
    data = request.json
    messages = data.get('messages', [])
    enable_reasoning = data.get('enableReasoning', True)
    enable_search = data.get('enableSearch', True)

    images_data = data.get('images')
    if images_data is None:
        legacy_image = data.get('image')
        images_data = [legacy_image] if legacy_image else []
    elif not isinstance(images_data, list):
        return Response("Invalid 'images' format", status=400, mimetype='text/plain')

    images_data = [img for img in images_data if img]
    if len(images_data) > MAX_IMAGES:
        return Response(f"Too many images: maximum {MAX_IMAGES} allowed", status=400, mimetype='text/plain')

    videos_data = data.get('videos')
    if videos_data is None:
        videos_data = []
    elif not isinstance(videos_data, list):
        return Response("Invalid 'videos' format", status=400, mimetype='text/plain')

    videos_data = [vid for vid in videos_data if vid]
    if len(videos_data) > MAX_VIDEOS:
        return Response(f"Too many videos: maximum {MAX_VIDEOS} allowed", status=400, mimetype='text/plain')

    if images_data and videos_data:
        return Response("Cannot send both images and videos in the same request", status=400, mimetype='text/plain')

    # Convert messages to OpenAI-compatible multimodal format (vLLM / llama-server)
    server_messages = []
    for i, msg in enumerate(messages):
        # If last message and media exist, use multimodal format
        if i == len(messages) - 1 and (images_data or videos_data):
            default_prompt = "비디오를 분석하시오" if videos_data else "이미지를 분석하시오"
            text_content = msg["content"] if msg["content"] else default_prompt
            if videos_data:
                content_blocks = []
                audio_transcripts = []
                for video_url in videos_data:
                    content_blocks.append({"type": "video_url", "video_url": {"url": video_url}})
                    if ENABLE_VIDEO_AUDIO:
                        transcript = transcribe_video_audio(video_url, VLLM_URL, MODEL_NAME)
                        if transcript:
                            audio_transcripts.append(transcript)
                            print(f"[video_audio] transcript: {transcript}", flush=True)
                        else:
                            print("[video_audio] no transcript (silent/NONE/skipped)", flush=True)

                if audio_transcripts:
                    joined_audio = "\n\n".join(audio_transcripts)
                    final_text = f"[영상 오디오 내용]\n{joined_audio}\n\n[사용자 요청]\n{text_content}"
                else:
                    final_text = text_content

                content_blocks.append({"type": "text", "text": final_text})
            else:
                content_blocks = [{"type": "text", "text": text_content}]
                for img_url in images_data:
                    content_blocks.append({"type": "image_url", "image_url": {"url": img_url}})
            server_messages.append({
                "role": "user",
                "content": content_blocks
            })
        else:
            server_messages.append(msg)

    system_prompt_section = [{
        "role": "system",
        "content": get_system_prompt()
    }]
    server_messages = system_prompt_section + server_messages

    vision_budget = VIDEO_VISION_TOKEN_BUDGET if videos_data else VISION_TOKEN_BUDGET

    def _build_payload(msgs, include_tools=False):
        payload = {
            "model": MODEL_NAME,
            "messages": msgs,
            "max_tokens": MAX_TOKENS,
            "temperature": TEMPERATURE,
            "top_p": TOP_P,
            "top_k": TOP_K,
            "chat_template_kwargs": {
                "enable_thinking": enable_reasoning,
                "thinking_budget": THINKING_BUDGET
            },
            "stream": True,
            "stream_options": {"include_usage": True},
            "mm_processor_kwargs": {
                "vision_token_budget": vision_budget
            },
        }
        if include_tools:
            payload["tools"] = [WEB_SEARCH_TOOL]
            payload["tool_choice"] = "auto"
        return payload

    def _stream_round(lines, state):
        is_thinking = False
        tool_calls_map = {}

        for line in lines:
            if not line:
                continue

            line = line.decode('utf-8')
            if not line.startswith('data: '):
                continue

            data_str = line[6:]
            if data_str == '[DONE]':
                break

            chunk_data = json.loads(data_str)
            choices = chunk_data.get('choices', [])

            if choices:
                delta = choices[0].get('delta', {})

                # 1. Handle Reasoning process (supports both vLLM 'reasoning' and Basalt/OpenAI 'reasoning_content')
                reasoning_chunk = delta.get('reasoning') or delta.get('reasoning_content')
                if reasoning_chunk:
                    if not is_thinking:
                        is_thinking = True
                        yield "\n\n<span style=\"font-size: 0.85em; color: #9e9e9e; line-height: 1.2; display: block;\">**Thinking:**<br>"

                    state["reasoning"] += reasoning_chunk
                    yield reasoning_chunk.replace("\n", "<br>")

                # 2. Handle Tool Calls streaming deltas
                tc_deltas = delta.get('tool_calls')
                if tc_deltas:
                    if is_thinking:
                        is_thinking = False
                        yield "</span>\n\n"

                    for tc_delta in tc_deltas:
                        idx = tc_delta.get('index', 0)
                        if idx not in tool_calls_map:
                            tool_calls_map[idx] = {
                                "id": tc_delta.get('id') or f"call_{idx}",
                                "type": tc_delta.get('type') or "function",
                                "function": {"name": "", "arguments": ""},
                            }
                        else:
                            if tc_delta.get('id'):
                                tool_calls_map[idx]["id"] = tc_delta['id']

                        fn_delta = tc_delta.get('function') or {}
                        if fn_delta.get('name'):
                            tool_calls_map[idx]["function"]["name"] += fn_delta['name']
                        if fn_delta.get('arguments'):
                            tool_calls_map[idx]["function"]["arguments"] += fn_delta['arguments']

                # 3. Handle actual Content
                chunk = delta.get('content')
                if chunk:
                    if is_thinking:
                        is_thinking = False
                        yield "</span>\n\n---\n\n"

                    if state["first_token_time"] is None:
                        state["first_token_time"] = time.time()

                    state["content"] += chunk
                    yield chunk

            # Handle metrics
            usage = chunk_data.get('usage')
            if usage:
                state["usage"] = usage

        if is_thinking:
            yield "</span>\n\n"

        if tool_calls_map:
            state["tool_calls"] = [tool_calls_map[idx] for idx in sorted(tool_calls_map.keys())]

    def _run_agent_stream():
        full_reply = ""
        start_time = time.time()
        first_token_time = None
        total_completion_tokens = 0
        last_prompt_tokens = 0
        last_cached_tokens = 0
        has_usage = False

        max_rounds = MAX_TOOL_ROUNDS if enable_search else 0
        search_calls_used = 0

        for round_idx in range(max_rounds + 1):
            allow_tools = enable_search and (round_idx < max_rounds) and (search_calls_used < MAX_TOOL_ROUNDS)
            payload = _build_payload(server_messages, include_tools=allow_tools)

            state = {
                "content": "",
                "reasoning": "",
                "tool_calls": [],
                "usage": None,
                "first_token_time": None,
            }

            with requests.post(VLLM_URL, json=payload, stream=True) as res:
                res.raise_for_status()
                yield from _stream_round(res.iter_lines(), state)

            if state["content"]:
                full_reply += state["content"]
            if first_token_time is None and state["first_token_time"] is not None:
                first_token_time = state["first_token_time"]

            usage = state["usage"]
            if usage:
                has_usage = True
                total_completion_tokens += usage.get('completion_tokens', 0)
                last_prompt_tokens = usage.get('prompt_tokens', 0)
                prompt_details = usage.get('prompt_tokens_details')
                if prompt_details:
                    last_cached_tokens = prompt_details.get('cached_tokens', 0)

            tool_calls = state["tool_calls"]
            if not tool_calls:
                break

            # Append assistant tool-call turn
            server_messages.append({
                "role": "assistant",
                "content": state["content"] or None,
                "tool_calls": tool_calls,
            })

            # Execute each tool call and append tool results
            for tc in tool_calls:
                fn = tc.get("function", {})
                fn_name = fn.get("name", "")
                raw_args = fn.get("arguments", "") or "{}"

                if fn_name == "web_search" and search_calls_used >= MAX_TOOL_ROUNDS:
                    server_messages.append({
                        "role": "tool",
                        "tool_call_id": tc["id"],
                        "name": fn_name,
                        "content": f"최대 검색 횟수({MAX_TOOL_ROUNDS}회)에 도달했습니다. 지금까지 수집한 검색 결과로 답변하세요.",
                    })
                    continue

                preview_query = ""
                try:
                    parsed_args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
                    if isinstance(parsed_args, dict):
                        preview_query = str(parsed_args.get("query", "")).strip()
                except json.JSONDecodeError:
                    pass

                if fn_name == "web_search":
                    search_calls_used += 1
                    if preview_query:
                        safe_q = preview_query.replace("<", "&lt;").replace(">", "&gt;")
                        yield f"\n\n<span style=\"font-size: 0.85em; color: #9e9e9e; display: block;\">🔍 검색 ({search_calls_used}/{MAX_TOOL_ROUNDS}): **{safe_q}**</span>\n\n"
                    else:
                        yield f"\n\n<span style=\"font-size: 0.85em; color: #9e9e9e; display: block;\">🔍 검색 ({search_calls_used}/{MAX_TOOL_ROUNDS})</span>\n\n"
                else:
                    yield f"\n\n<span style=\"font-size: 0.85em; color: #9e9e9e; display: block;\">🔧 도구 호출: **{fn_name}**</span>\n\n"

                executed_name, _, tool_result = _execute_tool_call(tc)
                server_messages.append({
                    "role": "tool",
                    "tool_call_id": tc["id"],
                    "name": executed_name,
                    "content": tool_result,
                })

        if has_usage and first_token_time is not None:
            end_time = time.time()
            ttft = first_token_time - start_time
            tg_time = end_time - first_token_time
            tg_speed = total_completion_tokens / tg_time if tg_time > 0 else 0
            stats_msg = (
                f"\n\n---\n<span style=\"font-size: 0.85em; color: #9e9e9e;\">"
                f"**FT:** {ttft:.2f}s | **TG:** {tg_speed:.2f} t/s | "
                f"↑{last_prompt_tokens}↓{total_completion_tokens} ↻{last_cached_tokens} </span>"
            )
            yield stats_msg

        # Pass pure content to frontend for history management
        yield f"__END_OF_TURN__{json.dumps(full_reply)}"

    def _batch_stream(stream_gen, max_chars=20, max_delay=0.8):
        buffer = ""
        last_yield_time = time.time()

        for chunk in stream_gen:
            buffer += chunk
            current_time = time.time()
            if len(buffer) >= max_chars or (current_time - last_yield_time) >= max_delay:
                yield buffer
                buffer = ""
                last_yield_time = current_time

        if buffer:
            yield buffer

    def generate():
        try:
            yield from _batch_stream(_run_agent_stream())
        except requests.exceptions.RequestException as e:
            print(f"Connection Error: {e}")
            yield "__CONNECTION_ERROR__"
        except Exception as e:
            print(f"Internal Server Error: {e}")
            yield "__SERVER_ERROR__"

    return Response(stream_with_context(generate()), mimetype='text/plain')
