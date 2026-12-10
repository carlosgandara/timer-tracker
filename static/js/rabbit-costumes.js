(() => {
    const costumes = document.querySelectorAll('[data-reaper-costume]');
    let midnight;

    function updateCostume() {
        const today = new Date();
        const month = today.getMonth() + 1;
        const day = today.getDate();
        let outfit = '';
        if (month === 1 && day <= 7) outfit = 'new-year';
        else if (month === 2 && day <= 14) outfit = 'valentine';
        else if (month === 10) outfit = 'halloween';
        else if (month >= 11) outfit = 'santa';

        for (const costume of costumes) {
            costume.style.display = outfit ? 'block' : 'none';
            if (outfit) costume.querySelector('use').setAttribute('href', `${costume.dataset.reaperCostume}#${outfit}`);
        }

        clearTimeout(midnight);
        const tomorrow = new Date(today.getFullYear(), today.getMonth(), day + 1);
        midnight = setTimeout(updateCostume, tomorrow - today);
    }

    window.addEventListener('pageshow', updateCostume);
    window.addEventListener('focus', updateCostume);
    updateCostume();
})();
