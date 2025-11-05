/**
 * Centralized State Management for Loggy
 *
 * Single source of truth: URL query parameters
 * All state reads from the URL, no JavaScript variables to keep in sync.
 */

const AppState = {
    /**
     * Get the current conversation ID from the URL
     * @returns {number|null} The conversation ID, or null if not set
     */
    get conversationId() {
        const params = new URLSearchParams(window.location.search);
        const id = params.get('conversation_id');
        return id ? parseInt(id, 10) : null;
    },

    /**
     * Check if the current conversation is archived
     * Reads from the sidebar element's data attribute
     * @returns {boolean} True if archived, false otherwise
     */
    get conversationIsArchived() {
        const id = this.conversationId;
        if (!id) return false;

        const element = document.querySelector(`[data-conversation-id="${id}"]`);
        return element?.getAttribute('data-conversation-archived') === 'true';
    },

    /**
     * Get the current conversation title
     * @returns {string} The conversation title, or empty string
     */
    get conversationTitle() {
        const id = this.conversationId;
        if (!id) return '';

        const element = document.querySelector(`[data-conversation-id="${id}"]`);
        return element?.getAttribute('data-conversation-title') || '';
    },

    /**
     * Navigate to a specific conversation
     * Uses full page navigation to ensure clean state
     * @param {number} conversationId - The conversation ID to navigate to
     */
    navigateToConversation(conversationId) {
        window.location.href = `/?conversation_id=${conversationId}`;
    },

    /**
     * Navigate to the home page (no conversation selected)
     */
    navigateToHome() {
        window.location.href = '/';
    },

    /**
     * Create a new conversation
     * Triggers HTMX request to create conversation endpoint
     */
    createNewConversation() {
        // The "+ New Chat" button handles this with HTMX
        // It will redirect to the new conversation page
        htmx.ajax('GET', '/html/new-conversation', {
            target: '#messages',
            swap: 'innerHTML'
        });
    },

    /**
     * Update the message form's action URL to point to the current conversation
     * Called automatically after HTMX swaps
     */
    syncFormAction() {
        const id = this.conversationId;
        const form = document.getElementById('message-form');

        if (!form) return; // Form doesn't exist (no conversation active)

        if (id) {
            form.setAttribute('hx-post', `/html/send-message/${id}`);
            htmx.process(form);
        }
    },

    /**
     * Update the sidebar to highlight the active conversation
     */
    syncSidebarHighlight() {
        const id = this.conversationId;

        // Remove all active highlights
        document.querySelectorAll('[data-conversation-id]').forEach(el => {
            el.classList.remove('conversation-active');
        });

        // Add highlight to active conversation
        if (id) {
            const activeElement = document.querySelector(`[data-conversation-id="${id}"]`);
            if (activeElement) {
                activeElement.classList.add('conversation-active');
            }
        }
    },

    /**
     * Update the header to show the current conversation title
     */
    syncHeaderTitle() {
        const titleElement = document.getElementById('active-conversation-title');
        if (!titleElement) return;

        const id = this.conversationId;
        if (id) {
            const title = this.conversationTitle;
            titleElement.textContent = title || 'Conversation';
        } else {
            titleElement.textContent = 'No conversation selected';
        }
    },

    /**
     * Update button visibility based on whether a conversation is active
     */
    syncButtonVisibility() {
        const id = this.conversationId;
        const isArchived = this.conversationIsArchived;

        const archiveButton = document.getElementById('archive-button');
        const exportButton = document.getElementById('export-button');
        const deleteButton = document.getElementById('delete-button');

        if (id) {
            // Show buttons
            archiveButton?.classList.remove('hidden');
            exportButton?.classList.remove('hidden');
            deleteButton?.classList.remove('hidden');

            // Update archive button text/styling
            if (archiveButton) {
                if (isArchived) {
                    archiveButton.textContent = 'Unarchive';
                    archiveButton.className = 'px-3 py-1 text-sm bg-blue-700 hover:bg-blue-600 text-white rounded transition-colors';
                } else {
                    archiveButton.textContent = 'Archive';
                    archiveButton.className = 'px-3 py-1 text-sm bg-gray-700 hover:bg-gray-600 text-gray-300 rounded transition-colors';
                }
            }
        } else {
            // Hide buttons
            archiveButton?.classList.add('hidden');
            exportButton?.classList.add('hidden');
            deleteButton?.classList.add('hidden');
        }
    },

    /**
     * Synchronize all UI elements with current state
     * Called automatically after HTMX swaps and page loads
     */
    syncUI() {
        this.syncFormAction();
        this.syncSidebarHighlight();
        this.syncHeaderTitle();
        this.syncButtonVisibility();
    },

    /**
     * Initialize state management
     * Sets up event listeners for automatic synchronization
     */
    init() {
        // Sync UI on initial page load
        this.syncUI();

        // Sync UI after every HTMX swap
        document.addEventListener('htmx:afterSwap', () => {
            this.syncUI();
        });

        // Sync UI after HTMX navigation (back/forward buttons)
        window.addEventListener('popstate', () => {
            this.syncUI();
        });

        console.log('AppState initialized', {
            conversationId: this.conversationId,
            isArchived: this.conversationIsArchived
        });
    }
};

// Initialize when DOM is ready
if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', () => AppState.init());
} else {
    AppState.init();
}

// Export for use in other scripts
window.AppState = AppState;
