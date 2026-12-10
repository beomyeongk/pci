const MAX_IMAGES = window.MAX_IMAGES || 4;

let chatHistory = [];
let selectedImages = [];
let lastSentImages = [];
let isSending = false;
let currentAbortController = null;

window.cancelRequest = function () {
    if (currentAbortController) {
        currentAbortController.abort();
    }
};

function updateRecentImagesBar() {
    const bar = document.getElementById('recentImagesBar');
    const btn = document.getElementById('loadRecentImagesBtn');
    if (!bar || !btn) return;

    if (!isSending && selectedImages.length === 0 && lastSentImages.length > 0) {
        btn.textContent = `↩ 최근 이미지 불러오기 (${lastSentImages.length}장)`;
        bar.style.display = 'flex';
    } else {
        bar.style.display = 'none';
    }
}

function renderImagePreviews() {
    const container = document.getElementById('imagePreviewContainer');
    container.innerHTML = '';

    if (selectedImages.length === 0) {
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

    container.style.display = 'flex';
    updateRecentImagesBar();
}

function addImages(files) {
    const imageFiles = files.filter((file) => file && file.type.startsWith('image/'));
    if (imageFiles.length === 0) return;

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

window.addEventListener('DOMContentLoaded', (event) => {
    chatHistory = [];
    lastSentImages = [];
    updateRecentImagesBar();
    console.log("Frontend Context Initialized");

    const options = {
        throwOnError: false,
        displayMode: true
    };
    marked.use(markedKatex(options));

    const input = document.getElementById('userInput');

    // Image preview function (supports multiple files)
    window.previewImages = function (fileInput) {
        if (fileInput.files && fileInput.files.length > 0) {
            addImages(Array.from(fileInput.files));
            fileInput.value = '';
        }
    };

    // Remove single image by index
    window.removeImage = function (index) {
        selectedImages.splice(index, 1);
        renderImagePreviews();
    };

    // Image reset function
    window.clearImages = function () {
        selectedImages = [];
        document.getElementById('imageInput').value = '';
        renderImagePreviews();
    };

    // Load most recently sent image set into preview area
    window.loadRecentImages = function () {
        if (lastSentImages.length === 0) return;
        selectedImages = lastSentImages.slice(0, MAX_IMAGES);
        renderImagePreviews();
    };

    // Handle clipboard image paste (Ctrl+V)
    input.addEventListener('paste', function (event) {
        const items = (event.clipboardData || event.originalEvent.clipboardData).items;
        const pastedImages = [];
        for (const item of items) {
            if (item.type.startsWith('image/')) {
                const file = item.getAsFile();
                if (file) pastedImages.push(file);
            }
        }
        if (pastedImages.length > 0) {
            event.preventDefault(); // Prevent default text paste
            addImages(pastedImages);
        }
        // Allow default behavior (text paste) if no image is present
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

async function send() {
    if (isSending) return;

    const input = document.getElementById('userInput');
    const chatbox = document.getElementById('chatbox');
    if (!input.value && selectedImages.length === 0) return;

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
        if (currentImages.length > 0) {
            lastSentImages = [...currentImages];
        }
        const enableReasoning = document.getElementById('enableReasoning').checked;
        const enableSearch = document.getElementById('enableSearch').checked;

        // Only store text in history (images are treated as one-time artifacts per user feedback)
        chatHistory.push({ "role": "user", "content": userMsg });

        // UI Display (include images if present)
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
            images: currentImages // Send images only for this turn
        };

        input.value = '';
        input.style.height = 'auto';
        clearImages();
        chatbox.scrollTop = chatbox.scrollHeight;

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

            // 3. Escape tildes only outside code blocks / inline code to prevent markdown parsing issues
            displayText = displayText.replace(/(```[\s\S]*?(?:```|$)|`[^`]*(?:`|$))|~/g, (match, code) => {
                return code ? code : '\\~';
            });

            botMsgDiv.innerHTML = marked.parse(displayText);
            botMsgDiv.querySelectorAll('a').forEach((link) => {
                link.target = '_blank';
                link.rel = 'noopener noreferrer';
            });
            chatbox.scrollTop = chatbox.scrollHeight;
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
            chatbox.scrollTop = chatbox.scrollHeight;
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
