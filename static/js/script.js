document.addEventListener('DOMContentLoaded', () => {
    // Mobile Sidebar Drawer & Backdrop
    const mobileToggle = document.getElementById('mobileToggle');
    const sidebar = document.getElementById('sidebar');
    const sidebarClose = document.getElementById('sidebarClose');
    const sidebarBackdrop = document.getElementById('sidebarBackdrop');

    const closeSidebar = () => {
        if (!sidebar) return;
        sidebar.classList.remove('open');
        if (sidebarBackdrop) sidebarBackdrop.classList.remove('visible');
    };

    const openSidebar = () => {
        if (!sidebar) return;
        sidebar.classList.add('open');
        if (sidebarBackdrop) sidebarBackdrop.classList.add('visible');
    };

    if (mobileToggle && sidebar) {
        mobileToggle.addEventListener('click', () => {
            if (sidebar.classList.contains('open')) {
                closeSidebar();
            } else {
                openSidebar();
            }
        });
    }

    if (sidebarClose) {
        sidebarClose.addEventListener('click', closeSidebar);
    }

    if (sidebarBackdrop) {
        sidebarBackdrop.addEventListener('click', closeSidebar);
    }

    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') {
            closeSidebar();
            const modal = document.getElementById('editProfileModal');
            if (modal && modal.style.display === 'flex') {
                modal.style.display = 'none';
            }
        }
    });

    // Live Table Filter for Top Search Bar
    const searchInput = document.getElementById('globalSearchInput');
    if (searchInput) {
        searchInput.addEventListener('input', () => {
            const query = searchInput.value.trim().toLowerCase();
            const tables = document.querySelectorAll('.searchable-table tbody');
            tables.forEach((tbody) => {
                const rows = Array.from(tbody.querySelectorAll('tr'));
                rows.forEach((row) => {
                    if (row.querySelector('.empty-state')) return;
                    const text = row.textContent.toLowerCase();
                    row.style.display = !query || text.includes(query) ? '' : 'none';
                });
            });
        });
    }

    const standardFilter = document.getElementById('standardFilter');
    if (standardFilter) {
        standardFilter.addEventListener('change', () => {
            standardFilter.form.submit();
        });
    }

    // Password Visibility Toggle
    const togglePasswords = document.querySelectorAll('.toggle-password');
    togglePasswords.forEach((toggle) => {
        toggle.addEventListener('click', function () {
            const input = this.previousElementSibling;
            if (!input) return;

            if (input.type === 'password') {
                input.type = 'text';
                this.classList.remove('fa-eye');
                this.classList.add('fa-eye-slash');
            } else {
                input.type = 'password';
                this.classList.remove('fa-eye-slash');
                this.classList.add('fa-eye');
            }
        });
    });
});
