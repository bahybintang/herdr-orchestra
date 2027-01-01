// Imported first. Radix and Sonner add <style> elements at run time, and the page's security policy accepts one only with this request's nonce.
// Scripts get no such door: only /app.js runs.
const nonce = document.querySelector<HTMLMetaElement>('meta[name=style-nonce]')?.content
const create = document.createElement.bind(document)
document.createElement = ((tag: string, options?: ElementCreationOptions) => {
  const node = create(tag, options)
  if (nonce && tag.toLowerCase() === 'style') node.setAttribute('nonce', nonce)
  return node
}) as typeof document.createElement
