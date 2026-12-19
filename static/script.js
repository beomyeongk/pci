const MAX_IMAGES = window.MAX_IMAGES || 4;
const MAX_VIDEOS = window.MAX_VIDEOS || 1;
const MAX_VIDEO_MB = window.MAX_VIDEO_MB || 30;
const MAX_VIDEO_BYTES = MAX_VIDEO_MB * 1024 * 1024;

const SCROLL_BOTTOM_THRESHOLD = 24;

let chatHistory = [];
let selectedImages = [];
let selectedVideos = [];
let lastSentMedia = { type: null, items: [] };
let isSending = false;
let currentAbortController = null;
let isAutoScrollLocked = true;
let hasUnreadContent = false;

function isNearBottom(el) {
    return el.scrollHeight - el.scrollTop - el.clientHeight <= SCROLL_BOTTOM_THRESHOLD;
}

function updateScrollBottomBtn() {
    const btn = document.getElementById('scrollBottomBtn');
    if (!btn) return;

    if (!isAutoScrollLocked) {
        if (hasUnreadContent) {
            btn.textContent = '↓ 새 메시지';
            btn.classList.add('has-new');
        } else {
            btn.textContent = '↓';
            btn.classList.remove('has-new');
        }
        btn.style.display = 'flex';
    } else {
        btn.style.display = 'none';
        btn.classList.remove('has-new');
    }
}

function scrollToBottom(force = false) {
    const chatbox = document.getElementById('chatbox');
    if (!chatbox) return;

    if (force) {
        isAutoScrollLocked = true;
        hasUnreadContent = false;
        chatbox.scrollTop = chatbox.scrollHeight;
        updateScrollBottomBtn();
    } else if (isAutoScrollLocked) {
        chatbox.scrollTop = chatbox.scrollHeight;
    } else {
        hasUnreadContent = true;
        updateScrollBottomBtn();
    }
}

window.scrollToBottomNow = function () {
    scrollToBottom(true);
};

window.cancelRequest = function () {
    if (currentAbortController) {
        currentAbortController.abort();
    }
};

function formatFileSize(bytes) {
    if (bytes < 1024 * 1024) {
        return `${(bytes / 1024).toFixed(0)}KB`;
    }
    return `${(bytes / (1024 * 1024)).toFixed(1)}MB`;
}

function updateRecentImagesBar() {
    const bar = document.getElementById('recentImagesBar');
    const btn = document.getElementById('loadRecentImagesBtn');
    if (!bar || !btn) return;

    const hasSelection = selectedImages.length > 0 || selectedVideos.length > 0;
    if (!isSending && !hasSelection && lastSentMedia.items.length > 0) {
        if (lastSentMedia.type === 'video') {
            btn.textContent = `↩ 최근 비디오 불러오기 (${lastSentMedia.items.length}개)`;
        } else {
            btn.textContent = `↩ 최근 이미지 불러오기 (${lastSentMedia.items.length}장)`;
        }
        bar.style.display = 'flex';
    } else {
        bar.style.display = 'none';
    }
}

function renderImagePreviews() {
    const container = document.getElementById('imagePreviewContainer');
    container.innerHTML = '';

    if (selectedImages.length === 0 && selectedVideos.length === 0) {
        container.style.display = 'none';
        updateRecentImagesBar();
        return;
    }

    selectedImages.forEach((src, index) => {
        const item = document.createElement('div');
        item.className = 'image-preview-item';

        const img = document.createElement('img');
        img.src = src;

        const removeBtn = document.createElement('button');
        removeBtn.className = 'remove-image';
        removeBtn.type = 'button';
        removeBtn.textContent = '×';
        removeBtn.onclick = () => removeImage(index);

        item.appendChild(img);
        item.appendChild(removeBtn);
        container.appendChild(item);
    });

    selectedVideos.forEach((vid, index) => {
        const item = document.createElement('div');
        item.className = 'image-preview-item';

        const video = document.createElement('video');
        video.src = vid.dataUrl;
        video.muted = true;
        video.controls = true;
        video.playsInline = true;

        const meta = document.createElement('div');
        meta.className = 'video-meta';
        meta.textContent = vid.size ? `${vid.name} (${formatFileSize(vid.size)})` : vid.name;

        const removeBtn = document.createElement('button');
        removeBtn.className = 'remove-image';
        removeBtn.type = 'button';
        removeBtn.textContent = '×';
        removeBtn.onclick = () => removeVideo(index);

        item.appendChild(video);
        item.appendChild(meta);
        item.appendChild(removeBtn);
        container.appendChild(item);
    });

    container.style.display = 'flex';
    updateRecentImagesBar();
}

function addImages(files) {
    const imageFiles = files.filter((file) => file && file.type.startsWith('image/'));
    if (imageFiles.length === 0) return;

    // Images and videos are mutually exclusive
    if (selectedVideos.length > 0) {
        selectedVideos = [];
        const videoInput = document.getElementById('videoInput');
        if (videoInput) videoInput.value = '';
    }

    const remaining = MAX_IMAGES - selectedImages.length;
    if (remaining <= 0) {
        alert(`이미지는 최대 ${MAX_IMAGES}장까지 첨부할 수 있습니다.`);
        return;
    }

    let filesToAdd = imageFiles;
    if (imageFiles.length > remaining) {
        alert(`이미지는 최대 ${MAX_IMAGES}장까지 첨부할 수 있습니다. (추가 가능: ${remaining}장)`);
        filesToAdd = imageFiles.slice(0, remaining);
    }

    filesToAdd.forEach((file) => {
        const reader = new FileReader();
        reader.onload = function (e) {
            if (selectedImages.length < MAX_IMAGES) {
                selectedImages.push(e.target.result);
                renderImagePreviews();
            }
        };
        reader.readAsDataURL(file);
    });
}

function addVideos(files) {
    const videoFiles = files.filter((file) => file && file.type.startsWith('video/'));
    if (videoFiles.length === 0) return;

    const validFiles = [];
    for (const file of videoFiles) {
        if (file.size > MAX_VIDEO_BYTES) {
            alert(`비디오 파일 크기는 최대 ${MAX_VIDEO_MB}MB까지 첨부할 수 있습니다. (${file.name}: ${formatFileSize(file.size)})`);
        } else {
            validFiles.push(file);
        }
    }
    if (validFiles.length === 0) return;

    // Images and videos are mutually exclusive
    if (selectedImages.length > 0) {
        selectedImages = [];
        const imageInput = document.getElementById('imageInput');
        if (imageInput) imageInput.value = '';
    }

    const remaining = MAX_VIDEOS - selectedVideos.length;
    if (remaining <= 0) {
        alert(`비디오는 최대 ${MAX_VIDEOS}개까지 첨부할 수 있습니다.`);
        return;
    }

    let filesToAdd = validFiles;
    if (validFiles.length > remaining) {
        alert(`비디오는 최대 ${MAX_VIDEOS}개까지 첨부할 수 있습니다. (추가 가능: ${remaining}개)`);
        filesToAdd = validFiles.slice(0, remaining);
    }

    filesToAdd.forEach((file) => {
        const reader = new FileReader();
        reader.onload = function (e) {
            if (selectedVideos.length < MAX_VIDEOS) {
                selectedVideos.push({
                    dataUrl: e.target.result,
                    name: file.name || 'video',
                    size: file.size || 0
                });
                renderImagePreviews();
            }
        };
        reader.readAsDataURL(file);
    });
}

window.addEventListener('DOMContentLoaded', (event) => {
    chatHistory = [];
    lastSentMedia = { type: null, items: [] };
    updateRecentImagesBar();
    console.log("Frontend Context Initialized");

    const options = {
        throwOnError: false,
        displayMode: true
    };
    marked.use(markedKatex(options));

    const input = document.getElementById('userInput');
    const chatbox = document.getElementById('chatbox');

    if (chatbox) {
        chatbox.addEventListener('scroll', function () {
            if (isNearBottom(chatbox)) {
                if (!isAutoScrollLocked || hasUnreadContent) {
                    isAutoScrollLocked = true;
                    hasUnreadContent = false;
                    updateScrollBottomBtn();
                }
            } else if (isAutoScrollLocked) {
                isAutoScrollLocked = false;
                updateScrollBottomBtn();
            }
        });
    }

    // Image preview function (supports multiple files)
    window.previewImages = function (fileInput) {
        if (fileInput.files && fileInput.files.length > 0) {
            addImages(Array.from(fileInput.files));
            fileInput.value = '';
        }
    };

    // Video preview function
    window.previewVideos = function (fileInput) {
        if (fileInput.files && fileInput.files.length > 0) {
            addVideos(Array.from(fileInput.files));
            fileInput.value = '';
        }
    };

    // Remove single image by index
    window.removeImage = function (index) {
        selectedImages.splice(index, 1);
        renderImagePreviews();
    };

    // Remove single video by index
    window.removeVideo = function (index) {
        selectedVideos.splice(index, 1);
        renderImagePreviews();
    };

    // Media reset function
    window.clearImages = function () {
        selectedImages = [];
        selectedVideos = [];
        const imageInput = document.getElementById('imageInput');
        if (imageInput) imageInput.value = '';
        const videoInput = document.getElementById('videoInput');
        if (videoInput) videoInput.value = '';
        renderImagePreviews();
    };

    // Load most recently sent media set into preview area
    window.loadRecentImages = function () {
        if (lastSentMedia.items.length === 0) return;
        if (lastSentMedia.type === 'video') {
            selectedImages = [];
            selectedVideos = lastSentMedia.items.slice(0, MAX_VIDEOS);
        } else {
            selectedVideos = [];
            selectedImages = lastSentMedia.items.slice(0, MAX_IMAGES);
        }
        renderImagePreviews();
    };

    // Handle clipboard media paste (Ctrl+V)
    input.addEventListener('paste', function (event) {
        const items = (event.clipboardData || event.originalEvent.clipboardData).items;
        const pastedImages = [];
        const pastedVideos = [];
        for (const item of items) {
            if (item.type.startsWith('image/')) {
                const file = item.getAsFile();
                if (file) pastedImages.push(file);
            } else if (item.type.startsWith('video/')) {
                const file = item.getAsFile();
                if (file) pastedVideos.push(file);
            }
        }
        if (pastedImages.length > 0) {
            event.preventDefault();
            addImages(pastedImages);
        } else if (pastedVideos.length > 0) {
            event.preventDefault();
            addVideos(pastedVideos);
        }
        // Allow default behavior (text paste) if no media is present
    });

    // Auto-adjust input field height
    input.addEventListener('input', function () {
        this.style.height = 'auto';
        this.style.height = (this.scrollHeight) + 'px';
    });

    // Send on Enter (desktop), allow new line on mobile
    input.addEventListener('keydown', function (event) {
        if (event.key === 'Enter' && !event.shiftKey) {
            // Check if device is mobile
            const isMobile = /Android|webOS|iPhone|iPad|iPod|BlackBerry|IEMobile|Opera Mini/i.test(navigator.userAgent);

            if (!isMobile) {
                event.preventDefault(); // Prevent default new line
                send();
            }
        }
    });
});

function parseMessageSegments(text) {
    const openMarker = '<details class="thinking-block"><summary>Thinking</summary><div class="thinking-content">';
    const closeMarker = '</div></details>';
    const segments = [];
    let cursor = 0;

    while (cursor < text.length) {
        const openIdx = text.indexOf(openMarker, cursor);
        if (openIdx === -1) {
            const mdText = text.slice(cursor);
            if (mdText.trim()) {
                segments.push({ type: 'md', text: mdText });
            }
            break;
        }

        if (openIdx > cursor) {
            const mdText = text.slice(cursor, openIdx);
            if (mdText.trim()) {
                segments.push({ type: 'md', text: mdText });
            }
        }

        const contentStart = openIdx + openMarker.length;
        const closeIdx = text.indexOf(closeMarker, contentStart);
        if (closeIdx === -1) {
            segments.push({
                type: 'thinking',
                html: text.slice(contentStart),
                streaming: true
            });
            break;
        }

        segments.push({
            type: 'thinking',
            html: text.slice(contentStart, closeIdx),
            streaming: false
        });
        cursor = closeIdx + closeMarker.length;
    }

    return segments;
}

function escapeTildesOutsideCode(text) {
    return text.replace(/(```[\s\S]*?(?:```|$)|`[^`]*(?:`|$))|~/g, (match, code) => {
        return code ? code : '\\~';
    });
}

function renderBotMessage(botMsgDiv, displayText) {
    const segments = parseMessageSegments(displayText);

    segments.forEach((seg, idx) => {
        let node = botMsgDiv.children[idx];

        if (seg.type === 'thinking') {
            if (!node || !node.classList.contains('thinking-block')) {
                const details = document.createElement('details');
                details.className = 'thinking-block';

                const summary = document.createElement('summary');
                summary.textContent = seg.streaming ? 'Thinking...' : 'Thinking';

                const content = document.createElement('div');
                content.className = 'thinking-content';

                details.appendChild(summary);
                details.appendChild(content);

                if (node) {
                    botMsgDiv.replaceChild(details, node);
                } else {
                    botMsgDiv.appendChild(details);
                }
                node = details;
            }

            node.classList.toggle('thinking-streaming', seg.streaming);
            const summary = node.querySelector(':scope > summary');
            const targetTitle = seg.streaming ? 'Thinking...' : 'Thinking';
            if (summary && summary.textContent !== targetTitle) {
                summary.textContent = targetTitle;
            }

            const content = node.querySelector(':scope > .thinking-content');
            if (content && content.dataset.rawLen !== String(seg.html.length)) {
                content.innerHTML = seg.html;
                content.dataset.rawLen = String(seg.html.length);
            }
        } else {
            if (!node || !node.classList.contains('msg-md-segment')) {
                const div = document.createElement('div');
                div.className = 'msg-md-segment';
                if (node) {
                    botMsgDiv.replaceChild(div, node);
                } else {
                    botMsgDiv.appendChild(div);
                }
                node = div;
            }

            if (node.dataset.rawText !== seg.text) {
                node.innerHTML = marked.parse(escapeTildesOutsideCode(seg.text));
                node.querySelectorAll('a').forEach((link) => {
                    link.target = '_blank';
                    link.rel = 'noopener noreferrer';
                });
                node.dataset.rawText = seg.text;
            }
        }
    });

    while (botMsgDiv.children.length > segments.length) {
        botMsgDiv.removeChild(botMsgDiv.lastChild);
    }
}

async function send() {
    if (isSending) return;

    const input = document.getElementById('userInput');
    const chatbox = document.getElementById('chatbox');
    if (!input.value && selectedImages.length === 0 && selectedVideos.length === 0) return;

    isSending = true;
    updateRecentImagesBar();
    currentAbortController = new AbortController();
    const sendBtn = document.querySelector('.send-btn');
    if (sendBtn) sendBtn.disabled = true;
    const cancelOverlay = document.getElementById('cancelOverlay');
    if (cancelOverlay) cancelOverlay.style.display = 'flex';

    try {
        const userMsg = input.value;
        const currentImages = [...selectedImages]; // Capture current images at time of sending
        const currentVideos = [...selectedVideos]; // Capture current videos at time of sending
        if (currentImages.length > 0) {
            lastSentMedia = { type: 'image', items: [...currentImages] };
        } else if (currentVideos.length > 0) {
            lastSentMedia = { type: 'video', items: [...currentVideos] };
        }
        const enableReasoning = document.getElementById('enableReasoning').checked;
        const enableSearch = document.getElementById('enableSearch').checked;

        // Only store text in history (media are treated as one-time artifacts)
        chatHistory.push({ "role": "user", "content": userMsg });

        // UI Display (include images/videos if present)
        const userMsgDiv = document.createElement('div');
        userMsgDiv.className = 'msg user';

        if (currentImages.length > 0) {
            const imagesWrapper = document.createElement('div');
            imagesWrapper.className = currentImages.length > 1 ? 'msg-images multi' : 'msg-images';
            currentImages.forEach((src) => {
                const img = document.createElement('img');
                img.src = src;
                imagesWrapper.appendChild(img);
            });
            userMsgDiv.appendChild(imagesWrapper);
        }

        if (currentVideos.length > 0) {
            const videosWrapper = document.createElement('div');
            videosWrapper.className = 'msg-videos';
            currentVideos.forEach((vid) => {
                const video = document.createElement('video');
                video.src = vid.dataUrl;
                video.controls = true;
                video.playsInline = true;
                videosWrapper.appendChild(video);
            });
            userMsgDiv.appendChild(videosWrapper);
        }

        if (userMsg) {
            const textSpan = document.createElement('span');
            textSpan.textContent = userMsg;
            userMsgDiv.appendChild(textSpan);
        }

        chatbox.appendChild(userMsgDiv);

        const payload = {
            messages: chatHistory,
            enableReasoning: enableReasoning,
            enableSearch: enableSearch,
            images: currentImages,
            videos: currentVideos.map((v) => v.dataUrl)
        };

        input.value = '';
        input.style.height = 'auto';
        clearImages();
        scrollToBottom(true);

        const response = await fetch('ask', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
            signal: currentAbortController.signal
        });

        const botMsgDiv = document.createElement('div');
        botMsgDiv.className = 'msg bot';
        chatbox.appendChild(botMsgDiv);

        if (!response.ok) {
            const errText = await response.text();
            botMsgDiv.innerHTML = `<em>요청 오류: ${errText || response.status}</em>`;
            botMsgDiv.style.color = '#ffaa00';
            chatHistory.pop();
            return;
        }

        const reader = response.body.getReader();
        const decoder = new TextDecoder("utf-8");
        let accumulatedText = "";
        while (true) {
            const { done, value } = await reader.read();
            if (done) break;

            accumulatedText += decoder.decode(value, { stream: true });

            // 1. Handle connection/server error
            if (accumulatedText.includes("__CONNECTION_ERROR__") || accumulatedText.includes("__SERVER_ERROR__")) {
                botMsgDiv.innerHTML = accumulatedText.includes("__CONNECTION_ERROR__") ? '<em>AI 서버가 미가동중입니다.</em>' : '<em>서버 내부 오류 발생</em>';
                botMsgDiv.style.color = '#ffaa00';
                chatHistory.pop(); // Remove the user message from history
                break;
            }

            // 2. Filter out hidden metadata for UI rendering
            let displayText = accumulatedText;
            if (accumulatedText.includes("__END_OF_TURN__")) {
                displayText = accumulatedText.split("__END_OF_TURN__")[0];
            }

            // 3. Render thinking blocks and markdown segments in-place so <details> stays clickable while streaming
            renderBotMessage(botMsgDiv, displayText);
            scrollToBottom(false);
        }

        // After stream completes, add the pure response to history
        if (accumulatedText.includes("__END_OF_TURN__")) {
            let parts = accumulatedText.split("__END_OF_TURN__");
            try {
                let fullReply = JSON.parse(parts[1]);
                chatHistory.push({ "role": "assistant", "content": fullReply });
            } catch (e) { }
        }
    } catch (e) {
        if (e.name === 'AbortError') {
            console.log('Request aborted by user');
            const abortMsgDiv = document.createElement('div');
            abortMsgDiv.className = 'msg bot';
            abortMsgDiv.style.color = '#ffaa00';
            abortMsgDiv.innerHTML = '<em>요청이 취소되었습니다.</em>';
            chatbox.appendChild(abortMsgDiv);
            scrollToBottom(false);
            chatHistory.pop(); // Remove the user message from history since the assistant didn't reply
        } else {
            console.error('Error in send():', e);
        }
    } finally {
        isSending = false;
        currentAbortController = null;
        if (sendBtn) sendBtn.disabled = false;
        const cancelOverlay = document.getElementById('cancelOverlay');
        if (cancelOverlay) cancelOverlay.style.display = 'none';
        updateRecentImagesBar();
    }
}
