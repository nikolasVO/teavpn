export class NotConnectedError extends Error {
  readonly operation: string;

  constructor(operation: string) {
    super(`Сервис не подключён: ${operation}`);
    this.name = "NotConnectedError";
    this.operation = operation;
  }
}

export class NotFoundError extends Error {
  constructor(entity: string, id: string) {
    super(`${entity} не найден: ${id}`);
    this.name = "NotFoundError";
  }
}

export class DomainError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "DomainError";
  }
}

export const isNotConnected = (e: unknown): e is NotConnectedError => e instanceof NotConnectedError;

export class ApiError extends Error {
  constructor(message: string, public readonly status: number) {
    super(message);
    this.name = "ApiError";
  }
}
