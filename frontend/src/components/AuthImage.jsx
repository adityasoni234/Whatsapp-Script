import { useEffect, useState } from 'react'
import { api } from '../services/api.js'

// <img> for endpoints that need the API token header. `version` forces a refetch when the image changes.
export default function AuthImage({ path, version, className = '', alt = 'Attached image' }) {
  const [src, setSrc] = useState(null)
  useEffect(() => {
    let url
    let live = true
    api.blobUrl(path).then((u) => { url = u; if (live) setSrc(u) })
    return () => { live = false; if (url) URL.revokeObjectURL(url) }
  }, [path, version])
  if (!src) return null
  return <img src={src} alt={alt} className={className} />
}
