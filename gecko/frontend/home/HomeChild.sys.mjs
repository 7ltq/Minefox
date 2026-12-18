export class MinefoxHomeChild extends JSWindowActorChild {
  emit(data) {
    this.contentWindow.dispatchEvent(new this.contentWindow.CustomEvent('MinefoxHomeResponse', { detail: Cu.cloneInto(data, this.contentWindow) }));
  }
  async handleEvent(event) {
    if (event.target !== this.document || typeof event.detail !== 'string' || event.detail.length > 12000000) return;
    let request;
    try {
      request = JSON.parse(event.detail);
      if (typeof request.id !== 'string' || request.id.length > 64) return;
      this.emit({id:request.id,acknowledged:true});
      const state = await this.sendQuery('MinefoxHomeRequest', request);
      this.emit({ id: request.id, state });
    } catch (error) {
      console.error('Minefox New Tab storage request failed:', error);
      if (request?.id) this.emit({ id: request.id, error: 'Your New Tab changes could not be saved.' });
    }
  }
  receiveMessage(message) {
    if (message.name === 'MinefoxHomeInit') this.emit({ ready: true });
    if (message.name === 'MinefoxHomeChanged') this.emit({ state: message.data });
  }
}
