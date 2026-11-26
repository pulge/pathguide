/** Generates a minimal, fixed script to sync the native app's Light/Dark theme into mobile/'s WebView. */
export function themeSyncScript(theme: 'light' | 'dark'): string {
  const mode = theme === 'dark' ? 'dark' : 'light';
  return (
    `try{` +
    `localStorage.setItem('pathguide.theme','${mode}');` +
    `document.documentElement.setAttribute('data-theme','${mode}');` +
    `var b=document.getElementById('theme');` +
    `if(b){b.dataset.mode='${mode}';}` +
    `}catch(e){}true;`
  );
}
