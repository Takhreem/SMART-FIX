// SMART FIX Global JS
document.addEventListener('DOMContentLoaded', () => {
    // Fade out flash messages automatically after 5 seconds if they exist
    const flashes = document.querySelectorAll('.animate-fade-in-down');
    flashes.forEach(flash => {
        setTimeout(() => {
            flash.style.opacity = '0';
            flash.style.transition = 'opacity 0.5s ease';
            setTimeout(() => flash.remove(), 500);
        }, 5000);
    });

    const imageInput = document.getElementById('issue-image');
    if (imageInput) {
        imageInput.addEventListener('change', async function(e) {
            const file = e.target.files[0];
            if (!file) return;

            const confSpan = document.getElementById('ai-confidence');
            const confInput = document.getElementById('confidence-input');
            const categorySelect = document.getElementById('category');
            
            if (confSpan) {
                confSpan.innerText = 'Analyzing Image...';
                confSpan.classList.add('animate-pulse');
            }
            
            const formData = new FormData();
            formData.append('image', file);
            
            try {
                const response = await fetch('/detect-category', {
                    method: 'POST',
                    body: formData
                });
                const data = await response.json();
                
                if (confSpan) confSpan.classList.remove('animate-pulse');
                
                if (data.category && data.confidence) {
                    if (categorySelect) categorySelect.value = data.category;
                    if (confInput) confInput.value = data.confidence;
                    if (confSpan) confSpan.innerText = `AI Confidence: ${data.confidence}%`;
                } else {
                    if (confSpan) confSpan.innerText = 'AI Detection Failed.';
                }
            } catch (err) {
                console.error(err);
                if (confSpan) {
                    confSpan.classList.remove('animate-pulse');
                    confSpan.innerText = 'AI Detection Error';
                }
            }
        });
    }
});
