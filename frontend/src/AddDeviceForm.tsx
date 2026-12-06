import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { AlertCircle, Plus, X } from 'lucide-react'
import { authenticatedFetch, PermissionError } from './api'

export type DeviceType = 'router' | 'switch' | 'server'

type DeviceFormValues = {
  device_id: string
  name: string
  device_type: DeviceType | ''
  ip_address: string
}

type FormErrors = Partial<Record<keyof DeviceFormValues, string>>

type AddDeviceFormProps = {
  token: string
  onClose: () => void
  onCreated: (name: string) => void
}

function isIPv4(value: string): boolean {
  const parts = value.split('.')
  return parts.length === 4 && parts.every((part) => /^(0|[1-9]\d{0,2})$/.test(part) && Number(part) <= 255)
}

function AddDeviceForm({ token, onClose, onCreated }: AddDeviceFormProps) {
  const dialogRef = useRef<HTMLDialogElement>(null)
  const requestRef = useRef<AbortController | null>(null)
  const [values, setValues] = useState<DeviceFormValues>({ device_id: '', name: '', device_type: '', ip_address: '' })
  const [errors, setErrors] = useState<FormErrors>({})
  const [requestError, setRequestError] = useState('')
  const [isSubmitting, setIsSubmitting] = useState(false)

  useEffect(() => {
    if (dialogRef.current && !dialogRef.current.open) {
      dialogRef.current.showModal()
      dialogRef.current.querySelector<HTMLInputElement>('#device-id')?.focus()
    }
  }, [])

  useEffect(() => () => requestRef.current?.abort(), [])

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (isSubmitting) return

    const deviceId = values.device_id.trim()
    const name = values.name.trim()
    const ipAddress = values.ip_address.trim()
    const nextErrors: FormErrors = {}
    if (!deviceId) nextErrors.device_id = 'Enter a device ID.'
    if (!name) nextErrors.name = 'Enter a device name.'
    if (!values.device_type) nextErrors.device_type = 'Choose a device type.'
    if (!isIPv4(ipAddress)) nextErrors.ip_address = 'Enter a valid IPv4 address.'
    setErrors(nextErrors)
    setRequestError('')
    if (Object.keys(nextErrors).length > 0) return

    setIsSubmitting(true)
    const controller = new AbortController()
    requestRef.current = controller
    try {
      const response = await authenticatedFetch('/devices', token, {
        method: 'POST',
        signal: controller.signal,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ device_id: deviceId, name, device_type: values.device_type, ip_address: ipAddress }),
      })
      if (response.status === 409) {
        setRequestError('A device with this ID already exists.')
      } else if (response.status === 422) {
        setRequestError('The device details were rejected. Check the fields and try again.')
      } else if (!response.ok) {
        setRequestError('Unable to register the device. Try again.')
      } else {
        onCreated(name)
      }
    } catch (error) {
      if (!controller.signal.aborted) setRequestError(error instanceof PermissionError ? 'You do not have permission to add devices.' : 'Unable to connect to the NetPulse API. Check the connection and try again.')
    } finally {
      if (!controller.signal.aborted) setIsSubmitting(false)
    }
  }

  return (
    <dialog
      ref={dialogRef}
      className="device-dialog"
      aria-labelledby="add-device-title"
      onClose={onClose}
      onCancel={(event) => { if (isSubmitting) event.preventDefault() }}
      onKeyDown={(event) => {
        if (event.key === 'Escape') {
          event.preventDefault()
          if (!isSubmitting) dialogRef.current?.close()
        }
      }}
    >
      <div className="dialog-heading">
        <div>
          <p className="eyebrow section-eyebrow">DEVICE DIRECTORY</p>
          <h2 id="add-device-title">Add device</h2>
        </div>
        <button type="button" className="dialog-close" title="Close" aria-label="Close" disabled={isSubmitting} onClick={() => dialogRef.current?.close()}>
          <X size={19} aria-hidden="true" />
        </button>
      </div>

      <form className="device-form" onSubmit={handleSubmit} noValidate>
        <div className="form-field">
          <label htmlFor="device-id">Device ID <span aria-hidden="true">*</span></label>
          <input id="device-id" autoFocus autoComplete="off" value={values.device_id} onChange={(event) => setValues({ ...values, device_id: event.target.value })} aria-invalid={Boolean(errors.device_id)} aria-describedby={errors.device_id ? 'device-id-error' : undefined} required />
          {errors.device_id && <span id="device-id-error" className="field-error">{errors.device_id}</span>}
        </div>
        <div className="form-field">
          <label htmlFor="device-name">Device name <span aria-hidden="true">*</span></label>
          <input id="device-name" autoComplete="off" value={values.name} onChange={(event) => setValues({ ...values, name: event.target.value })} aria-invalid={Boolean(errors.name)} aria-describedby={errors.name ? 'device-name-error' : undefined} required />
          {errors.name && <span id="device-name-error" className="field-error">{errors.name}</span>}
        </div>
        <div className="form-field">
          <label htmlFor="device-type">Device type <span aria-hidden="true">*</span></label>
          <select id="device-type" value={values.device_type} onChange={(event) => setValues({ ...values, device_type: event.target.value as DeviceType | '' })} aria-invalid={Boolean(errors.device_type)} aria-describedby={errors.device_type ? 'device-type-error' : undefined} required>
            <option value="">Select type</option>
            <option value="router">Router</option>
            <option value="switch">Switch</option>
            <option value="server">Server</option>
          </select>
          {errors.device_type && <span id="device-type-error" className="field-error">{errors.device_type}</span>}
        </div>
        <div className="form-field">
          <label htmlFor="device-ip">IPv4 address <span aria-hidden="true">*</span></label>
          <input id="device-ip" inputMode="decimal" autoComplete="off" placeholder="192.0.2.1" value={values.ip_address} onChange={(event) => setValues({ ...values, ip_address: event.target.value })} aria-invalid={Boolean(errors.ip_address)} aria-describedby={errors.ip_address ? 'device-ip-error' : undefined} required />
          {errors.ip_address && <span id="device-ip-error" className="field-error">{errors.ip_address}</span>}
        </div>

        {requestError && <div className="form-error" role="alert"><AlertCircle size={17} aria-hidden="true" /><span>{requestError}</span></div>}
        <div className="form-actions">
          <button type="button" className="secondary-button" disabled={isSubmitting} onClick={() => dialogRef.current?.close()}>Cancel</button>
          <button type="submit" className="primary-button" disabled={isSubmitting}>
            <Plus size={16} aria-hidden="true" />{isSubmitting ? 'Adding...' : 'Add device'}
          </button>
        </div>
      </form>
    </dialog>
  )
}

export default AddDeviceForm