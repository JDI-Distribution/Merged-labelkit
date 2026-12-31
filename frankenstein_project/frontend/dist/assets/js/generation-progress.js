/* Live Michaels progress and job polling, independent of a browser wait deadline. */
(function (global) {
  let active = false;
  let startedAt = 0;
  let timer = null;
  let route = '';
  let step = 0;
  const steps = ['Upload files', 'Read source files', 'Scan shipping labels', 'Reuse saved orders and build new ones', 'Save and package PDFs', 'Receive finished files'];
  const element = id => document.getElementById(id);

  // Counts describe the current phase, never an estimated percentage of total run time.
  function phaseFromDetail(detail) {
    const text = String(detail || '');
    let match;
    if (/Generation complete\. Downloading/i.test(text)) return { step: 5 };
    if (/Saving \d+ output pages|Preparing downloads and preview/i.test(text)) return { step: 4 };
    if ((match = text.match(/Assembling documents: (\d+) of (\d+) shipping pages checked/i))) {
      return { step: 3, completed: Number(match[1]), total: Number(match[2]), unit: 'shipping pages checked' };
    }
    if ((match = text.match(/Rendering page (\d+) of (\d+)/i))) {
      return { step: 3, completed: Number(match[1]) - 1, total: Number(match[2]), unit: 'pages built' };
    }
    if ((match = text.match(/Scanning labels: (\d+) of (\d+) pages/i))) {
      return { step: 2, completed: Number(match[1]), total: Number(match[2]), unit: 'pages scanned' };
    }
    if (/Preparing \d+ shipping-label pages/i.test(text)) return { step: 2 };
    if (/Combining Michaels|Reading XML|Loaded \d+ XML|Files uploaded|Matching Michaels|Resuming saved/i.test(text)) return { step: 1 };
    return null;
  }

  function renderStep(phase, complete = false) {
    if (phase) step = Math.max(step, phase.step);
    const items = element('generation-progress-steps').children;
    [...items].forEach((item, index) => {
      item.dataset.state = complete || index < step ? 'done' : index === step ? 'current' : 'pending';
      if (!complete && index === step) item.setAttribute('aria-current', 'step');
      else item.removeAttribute('aria-current');
      item.querySelector('span').textContent = complete || index < step ? '\u2713' : String(index + 1);
    });
    element('generation-step-label').textContent = complete ? 'File generation complete' : `Step ${step + 1} of ${steps.length}`;
    element('generation-phase-title').textContent = complete ? 'Ready to download' : steps[step];
    const bar = element('generation-progress-bar');
    bar.hidden = false;
    bar.setAttribute('aria-label', complete ? 'File generation complete' : steps[step]);
    if (complete) {
      bar.max = 1;
      bar.value = 1;
      element('generation-phase-count').textContent = 'Files ready';
    } else if (phase?.total > 0 && phase.step === step) {
      const count = Math.max(0, Math.min(phase.completed, phase.total));
      bar.max = phase.total;
      bar.value = count;
      element('generation-phase-count').textContent = `${count.toLocaleString()} / ${phase.total.toLocaleString()} ${phase.unit}`;
    } else if (phase) {
      bar.removeAttribute('value');
      element('generation-phase-count').textContent = 'In progress';
    }
  }

  function elapsed() {
    const seconds = Math.max(0, Math.floor((Date.now() - startedAt) / 1000));
    const hours = Math.floor(seconds / 3600);
    const minutes = Math.floor((seconds % 3600) / 60);
    return `${hours ? hours + 'h ' : ''}${minutes}m ${seconds % 60}s`;
  }

  function tick() {
    element('generation-elapsed').textContent = elapsed();
  }

  function stopTimer() {
    global.clearInterval(timer);
    timer = null;
    tick();
  }

  function show() {
    const dialog = element('generation-progress-dialog');
    dialog.hidden = false;
  }

  function start({ xmlFiles, pdfFiles, currentRoute, restoring = false }) {
    if (active) return;
    active = true;
    step = 0;
    route = currentRoute;
    startedAt = Date.now();
    const dialog = element('generation-progress-dialog');
    if (!dialog.dataset.bound) {
      dialog.addEventListener('cancel', event => {
        if (active) event.preventDefault();
      });
      dialog.dataset.bound = 'true';
    }
    dialog.dataset.state = 'processing';
    dialog.setAttribute('aria-busy', 'true');
    element('generation-progress-title').textContent = 'Preparing your Michaels documents';
    element('generation-progress-note').textContent = 'Large batches can take longer. Keep this tab open until your files are ready. You can use other tabs while this runs.';
    element('generation-workload').textContent = `${pdfFiles.length} shipping PDF${pdfFiles.length === 1 ? '' : 's'} and ${xmlFiles.length} XML file${xmlFiles.length === 1 ? '' : 's'}`;
    const bytes = [...xmlFiles, ...pdfFiles].reduce((sum, file) => sum + file.size, 0);
    const size = bytes >= 1024 * 1024 ? `${(bytes / (1024 * 1024)).toFixed(1)} MB`
      : bytes >= 1024 ? `${(bytes / 1024).toFixed(1)} KB` : `${bytes} bytes`;
    element('generation-upload-size').textContent = `${size} selected`;
    if (restoring) {
      element('generation-workload').textContent = 'Saved batch files';
      element('generation-upload-size').textContent = 'Using files already saved on the server';
    }
    element('generation-job-id').textContent = 'Waiting for job ID';
    element('generation-progress-stage').textContent = 'Uploading your files...';
    element('generation-progress-actions').hidden = true;
    element('generation-progress-bar').hidden = false;
    renderStep({ step: 0 });
    if (restoring) {
      renderStep({ step: 1 });
      element('generation-progress-stage').textContent = 'Loading saved execution...';
    }
    tick();
    timer = global.setInterval(tick, 1000);
    show();

  }

  function update(detail, resultId) {
    if (!active) return;
    element('generation-progress-stage').textContent = detail || 'Still processing...';
    renderStep(phaseFromDetail(detail));
    if (resultId) element('generation-job-id').textContent = `Job ${resultId}`;
    tick();
  }

  function finish({ downloadLabel, onDownload, onPreview, outputPages, fileCount, pendingPages = 0, reusedOrders, newOrders, message = '' }) {
    active = false;
    stopTimer();
    const dialog = element('generation-progress-dialog');
    dialog.dataset.state = 'complete';
    dialog.setAttribute('aria-busy', 'false');
    element('generation-progress-title').textContent = 'Your files are ready';
    element('generation-progress-note').textContent = 'Download your files before closing this tab. You can open the preview when you are ready.';
    element('generation-progress-stage').textContent = message || (outputPages > 0
      ? `${outputPages.toLocaleString()} output page${outputPages === 1 ? '' : 's'}${fileCount > 0 ? ' across ' + fileCount.toLocaleString() + ' file' + (fileCount === 1 ? '' : 's') : ''} ${outputPages === 1 ? 'is' : 'are'} ready.`
      : 'Generation and download preparation completed.');
    if (Number.isFinite(reusedOrders) && Number.isFinite(newOrders)) {
      element('generation-progress-stage').textContent += ` ${reusedOrders.toLocaleString()} saved orders reused; ${newOrders.toLocaleString()} newly generated.`;
    }
    renderStep(null, true);
    if (pendingPages) {
      dialog.dataset.state = 'partial';
      element('generation-progress-title').textContent = 'Matched files are ready';
      element('generation-progress-note').textContent = `${pendingPages} shipping page(s) still need a match. Download the matched output now. `
        + 'Add the missing XML or shipping labels and generate again. Saved orders are reused automatically.';
      element('generation-step-label').textContent = 'Matched output prepared';
      element('generation-phase-count').textContent = `${pendingPages} pending`;
      element('generation-progress-stage').textContent += ` ${pendingPages} shipping ${pendingPages === 1 ? 'label still needs' : 'labels still need'} a match.`;
    }
    element('generation-progress-actions').hidden = false;
    const download = element('generation-progress-download');
    download.hidden = false;
    download.textContent = downloadLabel;
    download.onclick = onDownload;
    const preview = element('generation-progress-preview');
    preview.hidden = false;
    preview.onclick = async () => {
      close();
      await onPreview();
    };
    element('generation-progress-close').textContent = 'Done';
    show();

  }

  function fail(error) {
    active = false;
    stopTimer();
    const dialog = element('generation-progress-dialog');
    dialog.dataset.state = 'error';
    dialog.setAttribute('aria-busy', 'false');
    const tooLarge = Number(error.status) === 413;
    element('generation-progress-title').textContent = tooLarge ? 'Upload too large' : error.jobFailed ? 'Generation failed' : 'Progress interrupted';
    element('generation-progress-note').textContent = tooLarge
      ? 'The upload was rejected as too large. Review the size limit below before choosing your files again.'
      : error.jobFailed
      ? 'The server reported a failure. Review the details below before retrying.'
      : 'Completion could not be confirmed. Keep the job ID below; avoid starting a duplicate run until the job status is checked.';
    if (element('generation-job-id').textContent === 'Waiting for job ID') {
      element('generation-job-id').textContent = 'No job ID was received.';
    }
    const rawMessage = error.message || 'The request could not be completed.';
    element('generation-progress-stage').textContent = /WinError 5|Permission denied|Access is denied/i.test(rawMessage)
      ? 'A temporary processing file could not be updated. Completed matches are kept; try this batch again.' : rawMessage;
    element('generation-progress-bar').hidden = true;
    element('generation-phase-title').textContent = error.jobFailed || tooLarge ? 'Processing stopped' : 'Progress interrupted';
    element('generation-phase-count').textContent = 'Completion unconfirmed';
    element('generation-progress-actions').hidden = false;
    element('generation-progress-download').hidden = true;
    element('generation-progress-preview').hidden = true;
    element('generation-progress-close').textContent = 'Close';
    show();

  }

  function close() {
    if (!active) element('generation-progress-dialog').hidden = true;
  }

  function pending(detail, interrupted = false) {
    active = false;
    stopTimer();
    const dialog = element('generation-progress-dialog');
    dialog.dataset.state = interrupted ? 'interrupted' : 'needs_matching';
    dialog.setAttribute('aria-busy', 'false');
    element('generation-progress-title').textContent = interrupted ? 'Continue batch to resume' : 'Waiting for matches';
    element('generation-progress-note').textContent = interrupted
      ? 'Choose Continue batch to resume from saved checkpoints. Completed orders keep their original numbers; unfinished work is retried.'
      : 'Add the missing XML or shipping-label PDFs and generate again. Saved files and completed orders are reused automatically; unmatched orders are not counted.';
    element('generation-progress-stage').textContent = detail;
    element('generation-phase-title').textContent = interrupted ? 'Saved progress available' : 'Pending XML matches';
    element('generation-phase-count').textContent = interrupted ? 'Continue to finish remaining work' : 'No printable matches yet';
    element('generation-progress-bar').hidden = true;
    element('generation-progress-actions').hidden = false;
    element('generation-progress-download').hidden = true;
    element('generation-progress-preview').hidden = true;
    element('generation-progress-close').textContent = 'Close';
    show();
  }

  async function waitForJob(resultId, { getStatus, onUpdate, sleep = ms => new Promise(resolve => global.setTimeout(resolve, ms)) }) {
    for (;;) {
      let data;
      try {
        data = await getStatus(resultId);
      } catch (error) {
        const status = Number(error.status || 0);
        if (status >= 400 && status < 500 && ![408, 429].includes(status)) throw error;
        // Recheck the same job after a transient connection/server failure.
        // This delay limits retry traffic; it does not limit processing time.
        onUpdate({ detail: 'Connection interrupted. Checking this same job again; keep this tab open.' });
        await sleep(2000);
        continue;
      }
      onUpdate(data);
      if (['complete', 'partial', 'needs_matching', 'interrupted'].includes(data.status)) return data;
      if (data.status === 'error') {
        const error = new Error(data.detail || 'Generation failed.');
        error.jobFailed = true;
        error.report = data.report;
        throw error;
      }
      await sleep(2000);
    }
  }

  global.LabelKitGenerationProgress = {
    start, update, finish, fail, close, pending, waitForJob, phaseFromDetail,
    isActive: () => active,
    lockedRoute: () => route,
  };
})(window);
