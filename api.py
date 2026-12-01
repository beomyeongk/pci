from flask import Blueprint, request, Response, stream_with_context
import requests
import json
import time
from config import SYSTEM_PROMPT, MODEL_NAME, MAX_TOKENS, TEMPERATURE, TOP_P, TOP_K, THINKING_BUDGET, VISION_TOKEN_BUDGET, MAX_IMAGES, VLLM_URL

api_bp = Blueprint('api', __name__)

@api_bp.route('/ask', methods=['POST'])
def ask():
    data = request.json
    messages = data.get('messages', [])
    enable_reasoning = data.get('enableReasoning', True)

    images_data = data.get('images')
    if images_data is None:
        legacy_image = data.get('image')
        images_data = [legacy_image] if legacy_image else []
    elif not isinstance(images_data, list):
        return Response("Invalid 'images' format", status=400, mimetype='text/plain')

    images_data = [img for img in images_data if img]
    if len(images_data) > MAX_IMAGES:
        return Response(f"Too many images: maximum {MAX_IMAGES} allowed", status=400, mimetype='text/plain')

    # Convert messages to vLLM/OpenAI multimodal format
    server_messages = []
    for i, msg in enumerate(messages):
        # If last message and images exist, use multimodal format
        if i == len(messages) - 1 and images_data:
            text_content = msg["content"] if msg["content"] else "이미지를 분석하시오"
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
        "content": SYSTEM_PROMPT
    }]
    server_messages = system_prompt_section + server_messages

    payload = {
        "model": MODEL_NAME,
        "messages": server_messages,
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
            "vision_token_budget": VISION_TOKEN_BUDGET
        },
    }

    def _parse_stream(lines):
        full_reply = ""
        full_reasoning = ""
        start_time = time.time()
        first_token_time = None
        is_thinking = False

        for line in lines:
            if not line:
                continue

            line = line.decode('utf-8')
            if not line.startswith('data: '):
                continue

            data_str = line[6:]
            if data_str == '[DONE]':
                if is_thinking:
                    yield "</span>\n\n"
                break

            data = json.loads(data_str)
            choices = data.get('choices', [])

            if choices:
                delta = choices[0].get('delta', {})

                # 1. Handle Reasoning process
                if 'reasoning' in delta:
                    if not is_thinking:
                        is_thinking = True
                        yield "\n\n<span style=\"font-size: 0.85em; color: #9e9e9e; line-height: 1.2; display: block;\">**Thinking:**<br>"

                    reasoning_chunk = delta['reasoning']
                    full_reasoning += reasoning_chunk
                    yield reasoning_chunk.replace("\n", "<br>")

                # 2. Handle actual Content
                chunk = delta.get('content')
                if chunk:
                    if is_thinking:
                        is_thinking = False
                        yield "</span>\n\n---\n\n"

                    if first_token_time is None:
                        first_token_time = time.time()

                    full_reply += chunk
                    yield chunk

            # Handle metrics
            usage = data.get('usage')
            if usage:
                end_time = time.time()
                completion_tokens = usage.get('completion_tokens', 0)
                prompt_tokens = usage.get('prompt_tokens', 0)
                
                cached_tokens = 0
                prompt_details = usage.get('prompt_tokens_details')
                if prompt_details:
                    cached_tokens = prompt_details.get('cached_tokens', 0)

                if first_token_time is not None:
                    ttft = first_token_time - start_time
                    tg_time = end_time - first_token_time
                    tg_speed = completion_tokens / tg_time if tg_time > 0 else 0

                    stats_msg = f"\n\n---\n<span style=\"font-size: 0.85em; color: #9e9e9e;\">**FT:** {ttft:.2f}s | **TG:** {tg_speed:.2f} t/s | ↑{prompt_tokens}↓{completion_tokens} ↻{cached_tokens} </span>"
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
            with requests.post(VLLM_URL, json=payload, stream=True) as res:
                yield from _batch_stream(_parse_stream(res.iter_lines()))
        except requests.exceptions.RequestException as e:
            print(f"Connection Error: {e}")
            yield "__CONNECTION_ERROR__"
        except Exception as e:
            print(f"Internal Server Error: {e}")
            yield "__SERVER_ERROR__"

    return Response(stream_with_context(generate()), mimetype='text/plain')
